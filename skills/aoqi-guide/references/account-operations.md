# 账号操作与接口

返回主文档：[SKILL.md](../SKILL.md)

## 拥有精灵与账号操作

- **未包装接口停止领取并报告**：领取/兑换/培养/挑战前先确认目标活动、商品或接口已有仓库标准包装脚本；遇脚本不支持的活动、Choice 任选、商品或写接口时，停止在只读识别阶段并报告未包装接口与只读状态，禁止用 `aoqi-api.py eval`、临时脚本、手动协议调用或 GUI 点击绕过包装发送写请求；等用户另行下达改进命令后再补充包装。
- **联盟商店（serverId=6）**：统一走 `scripts/aoqi-league-shop.py`（`eternalbattlefieldexchangeshop`，活动 1792）。只读 `1008_20260313_es_0` 取 `si6`（`ulv` 联盟建筑等级与各商品 `biX` 的 `dl/wl/ml/pl/tl/sl` 限购计数），个人贡献币余额读取 `LeagueService.myMemberInfo._contributionCoin`。静态配置 `scripts/data/league-shop.json`（29 项：`Choice` S/SS召唤师、`CommonEnhancePrize` 源兽升1阶 type92 / 元魂觉醒 type44、`BatchMaterial` 随机红星/材料/坐骑/服饰）；`--pick` 支持 `2:pet=raceId`、`2:petId=实例id`、`0:opt=#序号|ident|名称`、`6:qty=N`。默认只读预览；`--apply` 必须提供已批准的 `kind:select` 契约 `--task` 与用户确认原话 `--user-said`，写前刷新 `aoqi-owned.json`、逐笔 `aoqi-op-guard.py step`（surface `联盟商店兑换：<guardChoice>`），写前重读商店/余额/目标精灵，写后回读限购计数、个人贡献币与目标源兽阶数/元魂觉醒槽/素材库存，失败即停不重试；结果写仓库外 `aoqi-league-shop.json`。
- **荣誉勋章/成就奖励**：统一走 `scripts/aoqi-honor-medal.py`（`--op info|claim-achievement|claim-level`，`HonorMedalService` XT `131_1/131_2/131_3`）。`131_1` 只读读取 `s1..s4` 荣誉值、`t<id>.{p,lv,cpn}` 成就进度与已领等级、`tsgrec` 已领荣誉等级与 `pg/po` 精灵/皮肤奖励状态；`131_2 {t:<成就id>[,pi:<皮肤/精灵奖励id>]}` 领取成就下一个已达成的等级奖励（每成就一次一档），`131_3 {lv:<荣誉等级>[,pi:<皮肤/精灵奖励id>]}` 领取荣誉等级奖励。静态配置 `scripts/data/honor-medal.json` 来自官方 `honormedalconfig.json`；`claim-achievement/claim-level` 默认只读预览，写操作必须显式 `--apply --user-said <用户原话>`，写前重读 `131_1` 重新规划并阻断未达成/已领取/离线成就或无奖励等级，写后重新读取 `131_1` 校验已领等级、荣誉值增量或 `tsgrec`，失败即停不重试；结果只写仓库外 `aoqi-honor-medal.json`。
- **精灵图鉴获得方式只读查询**：用 `scripts/aoqi-pet-dict.py --race-id <raceId>` 或 `--name <精灵名>` 读取 `.spirits-cache/pet-dict.json`、`docs/data/pet-evo-config.json` 与 `aoqi-owned.json`，输出图鉴 `birth/send`、入口活动 `entryActivity`、获取方式分类与进化前置；`arrow_*` 入口的客户端动作是 `PetEvoPanelManager.tryEvoByPetDictionaryData -> toShowNewAct(entryActivity, "showEvolvePanel")`。需要核验入口是否在线时显式传 `--cdp`（复用已登录页面）或用户允许时 `--headless`，只读调用 `PetDictionaryDataService.getDataItemByRaceId` 与 `ActUtil.actIsOnline(entryActivity)`，`--raw-probe` 可离线回放；结果只写仓库外。`entry_offline`（入口活动不在线，点击走未开启提示）不能判可领取；`entry_online_unverified` 只表示活动配置存在，活动内领取条件与 `PetOpen` 未核验，也不能据此判可领取；`evoType=1/3` 的 `directOneLevelAvailable` 仅表示配置允许直接新获得，`petOpenVerified=false` / `directNewGainReady=null`，须按 `aoqi-pet-evo.py` 或对应活动包装确认 `PetOpen` 后另走用户确认。
- **精灵契约兽绑定/解绑**：统一走 `scripts/aoqi-contract.py`（`--op info|bind|unbind`；bind/unbind 需 `--summoner-id --summoned-id`）。默认只读预览；写操作必须显式 `--apply --user-said <用户原话>`，且写前重读背包+仓库与 `2_1_23` 契约信息。bind 使用 `BattleConfig.getSummonDefine` 计算金币费用（已契约过 `hasMakeOnce=true` 时金币 0，不再发材料命令；否则按未放材料补 `2_1_28 {si,ti,mi}` 再发 `2_1_19 {serid,sedid,ud:false,p:"-1#-1"}`），金币余额不足或未知、`2_1_23` 失败直接阻断，绝不用钻石补齐（不调用 `2_1_22`，`ud` 恒为 false）；unbind 在官方组合定义且双方等级>=50 时发 `2_1_20 {serid,sedid,ud:false}`，否则发失效契约解绑 `2_1_24 {serid,sedid}`。任一请求失败立即停不重试，写后回读双方 `summonedId/summonerId` 互相指向；结果只写仓库外 `aoqi-contract.json`。`--offline` 只做本地拥有/等级/占用预检，不能验证官方组合或替代实时校验。
- **每日签到与每日/周活跃奖励**：统一走 `scripts/aoqi-daily.py`（`--op info|sign|claim`）。`SignGetPrize` 活动 `ai=5784`：`1019_0 {ai:5784}` 读取签到天数 `t`、今日已签 `hs` 与奖励 `bX.oo`；`1019_4 {ai:5784,name:"sign"}` 今日签到；`1019_1 {ai:5784,bi:<serverIndex>}` 领取固定奖励（当前仅第 11 天 `万变红星*1`）。`TimelinessActExtension`：`1008_20170623_dt_0` 读取今日/本周活跃 `av/wav` 与已领数组 `bi/wbi`；`1008_20170623_dt_1 {ci,bi}` / `1008_20170623_dt_2 {ci,bi}` 领取今日/本周活跃档位（阈值今日 `[10,20,30,60,100]`、本周 `[150,300,600,900,1200]`），`ci` 通过页面 `AQLib.ActUtil.getNewChangeSetId()` 生成。签到第 1–10 天均为任选奖励（`type=2`），脚本仅列出 `needsSelect` 不发送 `ch`；状态字段缺失或未知直接阻断全部领取。`sign`/`claim` 默认只读预览，写操作必须显式 `--apply --user-said <用户原话>`，写前重读状态并重新生成计划，逐项写后回读，失败即停不重试；结果只写仓库外 `aoqi-daily.json`。
- **阵型方案列表/切换/改名**：统一走 `scripts/aoqi-formation.py`（`--op list|switch|rename`，`PJXExtension`）。`2_2_10 {}` 读取 `fis`（`cfid` 当前阵型、`fl` 常规阵型）与 `plan17`（`cpid` 当前方案、`fl` 多方案条目），条目字段含 `id/lv/ps/p/n`；`2_2_11 {id,p}` 切换当前阵型方案；`2_2_19 {id,p,n}` 重命名方案，`r=104` 为敏感名称。`switch`/`rename` 默认只读预览，写操作必须显式 `--apply --user-said <用户原话>`；写前重读并重新校验目标，同一 `formationId` 多方案未传 `--plan`、目标已是当前方案、目标不存在、空名或换行名直接阻断；写后回读当前阵型/方案或方案名称，回读不一致或失败即停不重试；结果只写仓库外 `aoqi-formation.json`。
- **邮件/离线附件**：统一走 `scripts/aoqi-mail.py`（`--op info|claim|read|delete`，`MailBoxExtension`）。`62_2 {}` 读取全部邮件 `al`（`li/sn/tt/ct/st/rd/gt/gf`）；`62_4 {li}` 标记已读；`62_6 {lis,ci}` 批量领取附件（单次最多 100 封，`ci` 用 `AQLib.ActUtil.getNewChangeSetId()` 生成，回包 `lis` 为实际领取列表、`ra=false` 表示仅领未达上限部分）；`62_3 {lis}` 删除已读且无未领取附件的邮件（单次最多 40 封）。错误码 `10/11/13/14/15/17` 与 `$="1-1000"` 映射提示；缺 `rd/gt` 或 `gf` 无法解析直接阻断领取。`claim/read/delete` 默认只读预览，写操作必须 `--apply --user-said <用户原话>`；写前重读并重新规划、写后回读 `gt=true`/`rd=true`/邮件消失，返回的 `lis` 为请求子集时标记 `partial` 并停止不重试；结果只写仓库外 `aoqi-mail.json`。
- **精灵基础操作**：统一走 `scripts/aoqi-pet-basic.py`（`--op info|heal|follow|rename`，`PJXExtension`）。治疗费用按客户端公式 `sum(ceil(0.4*level*(maxHp-curHp)/maxHp))`（非租借背包精灵）；VIP 发送 `QiQiExtension` `27_4 {}`，VIP 周年或非 VIP 发送 `2_1_17`（payload `null`），普通非 VIP 写前校验金币余额，写后逐只 `2_1_R {pi}` 回读 `chp>=maxHp`。`2_1_12 {id}` 设置跟随（0 取消跟随），回包 `fpid` 与 `PetDataService.getCurFollowPetId()` 回读校验；`2_1_30 {petId,name}` 修改精灵名，`2_1_R` 回读名称，`r=6` 为名字有违规字符。`heal/follow/rename` 默认只读预览，写操作必须 `--apply --user-said <用户原话>`；写前重读并重新校验，回读不一致或失败即停不重试；结果只写仓库外 `aoqi-pet-basic.json`。
- **精灵多形态切换**：统一走 `scripts/aoqi-multiform.py`（`--op info|switch`，`PetSkinExtension`）。只读读取 `PetDataService.getMyPets(0,false)` 与 `MultipleFormPetService.getSwitchPetRaceIds(raceId)`（配置组来自 `MultipleFormPetConfig.FORM_CONF`），输出每个背包精灵的当前 `raceId` 与同组 `forms / formNames`；`1020_1_0 {pi:<精灵实例id>, ti:<目标形态raceId>}` 切换形态，目标必须属于同组且不是当前形态，租借精灵不能切换。`switch` 默认只读预览，写操作必须 `--apply --user-said <用户原话>`；写前重读并重新生成计划，写后以 `PJXExtension` `2_1_R {pi}` 回包 `p.r` 和背包状态双重校验 `raceId == targetRaceId`，回读不一致或失败即停不重试；结果只写仓库外 `aoqi-multiform.json`。
- **精灵皮肤**：统一走 `scripts/aoqi-petskin.py`（`--op info|switch|try|buy|exchange|share`，`PetSkinExtension`）。`1020_0`（payload null）返回 `gs` 皮肤组状态（`g/tr/hg/hs`，`g` 对应 `getAllPetSkins()[g-1]`）；只读结合 `ChangePetSkinService.getAllPetSkins()`、`getSwitchSkinPetRaceIds(raceId,true)` 与 `ItemService.getMyItemQuantityById` 列出皮肤配置/余额/材料与每个精灵可用皮肤。写命令：`switch` 发送 `1020_1 {pi,si}`（目标可为本体 raceId 或已拥有/试用中皮肤），`try` 发送 `1020_3 {pi,si}`（校验体验卡 `tryingCardId` 库存）、`buy` 发送 `1020_0_0 {si}`（canonical raceId，校验钻石≥`price`）、`exchange` 发送 `1020_0_1 {si}`（校验 `exchangingMaterial` 库存≥`num`）、`share` 发送 `1020_2 {si}`（仅已拥有且未领分享奖励）。合体海报、租借精灵、状态未知、余额/材料不足或未拥有时阻断；写操作默认只读预览，必须 `--apply --user-said <用户原话>`，写前重读并重新规划，写后重新 `1020_0` 校验拥有/试用/分享状态与钻石/材料扣减（`switch/try` 另用 `2_1_R {pi}` 回读 `raceId`），回读不一致或失败即停不重试；结果只写仓库外 `aoqi-petskin.json`。
- **VIP 周/月礼包**：统一走 `scripts/aoqi-vipgift.py`（`--op info|claim --gift weekly|monthly|both`，`GiftBagExtension`）。`VipService.myVipLevel`（0–6）决定周礼包 id `[79,53,54,55,56,57,98]` 与月礼包 id `[58,58,58,58,58,58,99]`；`33_3 {ids:[weeklyId,monthlyId]}` 返回等长 `ids/r` 数组，`r==1` 为可领取；`33_2 {id,ci}` 领取（`ci` 用 `AQLib.ActUtil.getNewChangeSetId()` 生成）。月礼包要求 `myVipLevel>0`；`claim` 默认只读预览（含 `skipped` 跳过原因），写操作必须 `--apply --user-said <用户原话>`，写前重读并重新规划，逐项写后重新 `33_3` 校验 `r!=1`，服务端失败、回读不一致或部分成功均立即停止不重试；结果只写仓库外 `aoqi-vipgift.json`。
- 判断账号拥有哪些精灵：只用现成 `scripts/aoqi-scan.py` 及其缓存 `aoqi-owned.json` / `aoqi-own-pool.json` / `aoqi-own-panels.json`，**不要手动翻背包逐只查看**。
- 新增模型后不需要重新登录账号，刷新候选池与实际面板用：
  ```bash
  python3 scripts/aoqi-scan.py --regen-pool
  ```
- `aoqi-scan.py` 按需刷新，默认 `--need owned,pool`：只读背包 + 仓库列表并更新拥有清单/候选池（约 15 秒），跳过仓库逐只 `viewSinglePet` 详情补抓；未请求的 `cards` / `panels` 保持旧缓存，不再被空结果覆盖。
- 检查保存的账号凭据用 `python3 scripts/aoqi-scan.py --check-credential`：只读校验 `.aoqi-login/account.json` 字段/权限并试换一次 `h5_auth_sid`，不启动浏览器、不扫描、不写缓存；登录回调对 HTTP 429/5xx 与网络异常有限重试，重试耗尽提示“登录服务暂时不可用、未判定凭据失效”，只有 4xx 拒绝才提示重新扫码。
- 需要昵称卡用 `python3 scripts/aoqi-scan.py --need cards`；需要面板时先用 `python3 scripts/aoqi-scan.py --need panels`（背包面板 + 复用旧仓库面板，合并写入 `aoqi-own-panels.json`），只有养成/换装后确认某几只精灵面板才用 `python3 scripts/aoqi-scan.py --need panels --panel-sids 321581,322228` 定点补抓（只对命中的仓库精灵逐只 `viewSinglePet`）；`--refresh-panels` 才是全量补抓（耗时数分钟，非必要不用）。
- 不确定该刷新什么时用 `python3 scripts/aoqi-refresh.py --need owned,pool,panels --panel-sids 321581 --check` 先检查新鲜度；去掉 `--check` 只刷新缺失/过期域。离线派生只用 `--regen-pool` / `--regen-panels`（不登录、不清空旧面板/昵称卡）。
- 已有登录页面的浏览器调试端口时可用 `--cdp http://127.0.0.1:9333` 复用会话，避免重新登录顶号。领取/选精灵前的刷新用 `scripts/aoqi-preclaim-refresh.py`：只刷新拥有身份字段，保留旧面板与昵称卡，候选池仅内容变化时重写。
- 账号养成（升级、星神、星轮等）只做用户点名的项目，不碰年费福利或其它活动；优先走游戏接口完成（已实测经验池升级 `PetExpPoolService.levelUp`），不再强制走可视化；账号写接口必须先有用户明确指令，结果写仓库外并回读验证。
- **契约兽关系采集与排除**：`aoqi-scan.py` 扫描背包宠物时记录实时接口的 `summonerId / summonerRaceId / summonedId`（详情补抓同步），`aoqi-owned.json` 的宠物对象保留非零关联；生成候选池（`apply_scan_result` / `regen_pool_from_owned`）时排除 `summonerId>0` 的契约兽，禁止把契约兽当普通可上阵精灵。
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
- 无头页面卡在“100% 正在加载游戏”时先看正文/加载资源与当前本地时间：夜间停服从凌晨 02:00 开始；只有正文出现“夜已经很深了 / 探险时间”或加载 `closed/closed*.mix` 才判为夜间停服。02:00 前停在 100% 加载按页面加载/会话/网络异常排查，不得判为停服或反复重登；客户端就绪检查要求 `AQLib/ServiceContainer/ExtMap/SocketClient.instance.sendXtMessage` 可用且加载页 `.page` 已隐藏/淡出（计算 opacity ≤ 0.05），超时会返回带时间判断的加载卡住诊断。无头页面的关键资源（document/script/stylesheet/xhr/fetch）返回 4xx/5xx 或请求失败、出现“浏览器版本较低”兜底提示时，自动重新加载页面最多 3 次（退避 1.5s/3s）并汇总失败资源 URL 与状态码；夜间停服不触发重试。
- 只读查询可直接做；会改变账号状态的接口（放生、转移、治疗、上阵、领取、购买、活动领取、养成写操作等）必须用户点名后才可调用，只执行点名的养成项，不主动翻活动接口。
- 主线「逐梦之途」活动接口统一走 `scripts/aoqi-newbietraining.py`（活动名 `newbietraining`，ACT_ID 5545，HUD 名称「逐梦之途」；客户端 `NT_Client` 继承 `ClientXT`）：只读查询 `1034_2_0 {}`，写命令包括 `1034_2_1` 切图 `{mapId}`、`1034_2_2` 移动 `{mapId,node}`、`1034_2_3/4` 普通/Boss 挑战 `{ci}`、`1034_2_5` 快速通过 `{ci}`、`1034_2_6` 开箱 `{ci}`、`1034_2_7` 通行证挑战 `{ci}`、`1034_2_8` 视频通过 `{ci}`、`1034_2_20` 节点通关奖励 `{ci,mi,ni}`、`1034_2_21` 任务奖励 `{ci,tk}`、`1034_2_22` 完成引导 `{id}`、`1034_2_23` 老玩家补偿 `{ci,ch}`；`ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。脚本用 `scripts/data/newbietraining-tasks.json`（来自客户端 `TASK_CONFIG` 的公开静态配置）把任务进度 `tkXX` 映射到任务说明与奖励，默认只读输出 `stateBefore`（含 `claimableCount`/`claimableTasks`/`claimableRewardSummary`）；`--op claim-tasks` 默认只读预览，显式 `--apply --user-said <用户原话>` 才逐条调用 `1034_2_21` 批量领取并在写后回读 `1034_2_0`，任何失败即停止，结果只写仓库外。`--op auto-challenge` 默认只读列出地图/节点计划；显式 `--apply --user-said <用户原话>` 才按 `--maps`（默认 1..6）顺序切换地图、移动到节点、逐小关 `quick-pass`（返回 `-8/-9` 时普通关回退 `1034_2_3`、精英关回退 `1034_2_4`，要求 `br.win==0` 且 `ps` 前进）、`open-box` 开宝箱、需要时 `pass-reward` 领取带 `finishBonus` 节点奖励；战斗回包若同时带 `br` 与 `r=-6`/`$`，以 `br.win` 判胜负而不当成协议错误。可选 `--lineup-file` 传入 `scripts/aoqi-newbietraining-lineup.py` 的离线候选计划：首次战斗前写候选 0 阵型，战斗失败自动按顺序尝试下一候选（`--max-lineup-tries` 限制，默认全部候选），全部失败才停止并报告 `battle-lost`；挑战间隔默认 6000ms，回包没有 `br` 时视为未结算，同阵退避重试（默认 3 次）而不是误判失败或切换阵容；每完成一小关/领奖/失败换阵向 stderr 输出带耗时进度并写入结果 `progress`（节点奖励 `PetOpen`/`PetGain` 编号会按官方图鉴名自动补成“开启进化/直接获得 + 精灵名（编号）”，其中 `PetOpen` 对应官方 `pet-evo-config.evoType=3` 时同时输出 `directNewGain=true` 并在文案标注“可直接新获得”，禁止只报裸编号，也不得把可直接新获得的精灵当缺精灵阻塞），执行时必须分阶段或按节点汇报，禁止长时间静默；助力关 `levelType=3` 快速通过失败后走 `1034_2_7` 实战（payload 需当前阵型 `toServerObj()`，`build_js` 已按 `helperFormation` 自动合并），同样支持候选轮换；`--op set-formation --ps ... [--hero-skill ...] [--psychics-skill ...] [--affix ...]` 用于恢复阵型，默认只读预览，`--apply --user-said` 才发送 `2_2_14` 并回读校验；`set-formation` 与 `auto-challenge --lineup-file` 会在连接游戏前按 `--owned`（默认仓库外 `../aoqi-owned.json`）校验收到的阵型/候选串：快照中 `summonerId>0` 的契约兽不得单独上阵，必须与召唤师同时出现且召唤师在 2 号位、契约兽在 3 号位，否则报错阻断；`auto-challenge --lineup-file` 也支持 `--hero-skill` / `--psychics-skill` / `--affix`，换阵时一并写入并记录回读值；`--max-nodes N` 按节点边界限制单次批次；`--max-duration-sec N`（默认 120，0=不限）为单批次时间上限，到点在关卡/战斗边界停止，结果置 `timeBudgetReached=true`、`stopReason="time-budget"`，避免长时间无进展占着批次。每步写后回读状态，其它无法自动处理的情况立即停止并报告；关卡结构来自 `scripts/data/newbietraining-stages.json`（客户端 `NODE_CONFIG`/`LEVEL_CONFIG` 归档），`ps` 只对当前地图有效。新增只读 `--op enemy-team`：可传 `--team-id`，或传 `--map-id --node --level-index` 从关卡 `typeParams` 解析实战关卡敌方队伍 id；脚本调用 `ConfigureFormation.getFormationObjByTeamId` 与 `PetDictionaryDataService`，输出含 `teamId/ps/heroSkill/pose` 的 JSON，可直接交给 `scripts/aoqi-newbietraining-lineup.py --enemy-team` 生成属性克制候选，结果只写仓库外。新增只读 `--op claimable`：在同一只读 `1034_2_0` 状态上结合 `claimablePets` 报告输出 `directClaimablePets` 与 `statusCounts`（`owned` / `already_obtained_evolved` / `locked` / `pass_reward_pending` / `already_gained` / `needs_verification` / `direct_claim_available`）；仅 `direct_claim_available` 可进入领取提示，已拥有后续进化形态（沿 `pet-evo-config.requiredRaces` 有向进化边判定）不得再报可直接新获得，`curpo=false` 提示先执行 `--op pass-reward`，`curpg=true` 表示已领取过，非当前地图缺少 `curpo/curpg` 记 `needs_verification`；结果只写仓库外。新增只读 `--op strategy`（同一只读会话调用 `normalchallengestrategies` 协议 `1036_1 {id: teamId}`，参数同 enemy-team 或 `--team-id`）：解析 `ofl.ps` 槽位到 `ofl.cl` 的 raceId、按官方进化链族和背包+仓库实例分析拥有情况，缺失精灵读取官方 `evoType` 与逐梦之途 `PetOpen/PetGain` 奖励：`evoType=1/3` 须按当前地图 `curpo/curpg` 确认 `PetOpen` 已开启且未拥有目标或后续进化形态，才输出 `directClaimAvailable=true` 与 `pi=-1,ch:0` 直接新获得提示；`curpo=false` 标为需先领节点奖励，非当前地图或状态缺失不得判为可直接领取；结果只写仓库外，不发送 `1036_5/6/7` 写命令。
- 精灵进化/新获得统一走 `scripts/aoqi-pet-evo.py`（XT `1022_1`，默认只读预览，`--apply --user-said` 才写并先刷新拥有缓存）：按 `docs/data/pet-evo-config.json` 的 `evoType / requiredRaces / cmdEvoId` 分派；`evoType=2` 仅放入前置进化（`pi=<前置实例>,ch:1`），`evoType=3` 新获得或进化在有前置时优先放入进化、无前置或显式 `--pi -1` 时发送 `pi=-1,ch:0` 直接新获得（前提为游戏内该精灵 `PetOpen` 面板已开启，如逐梦之途对应节点通关并领取奖励），`evoType=1` 仅允许直接新获得；写后回读背包+仓库核对目标数量增加（直接新获得不得误判前置未减少）。
- 精灵羁绊/团队接口统一走 `scripts/aoqi-relation.py`（客户端 `RelationService` / `RelationClient`，XT `2_43_1` 读信息、`2_43_2 {pids}` 激活成员、`2_43_3 {pids}` 战力验证、`2_43_4` 领阶段奖励）：`--op info [--team-id 70]` 只读列出团队点数/阶段/成员 `isActivated / verifiedZdl / reqVerifyZdl` 与背包实例匹配（含 `packPetId / packPower`），`activate` / `verify-zdl` / `claim-phase` 默认只读预览，只有显式 `--apply --user-said <用户原话>` 才写；`activate` 自动选择队内未激活且背包有匹配精灵的成员，`verify-zdl` 必须先激活且 `packPower >= reqVerifyZdl` 否则拒绝，写前读 `2_43_1`、写后用新页面重读 `2_43_1` 校验成员状态与点数增量，任何失败即停并报告；阶段 1–3 无阶段奖励（`hasReward=false`）不可领取；该脚本只做接口包装，不自动替用户选择或领取奖励，也不绕过账号写入门禁。
- 活动奖励领取统一走 `scripts/aoqi-activity.py`：默认只读预览，只有用户点名并显式 `--apply --activities <活动名>` 才调用领取接口；当前支持 `fiveday`（五日目标固定任务奖励，按官方 TASKS 阈值判定；预览必须展示任务描述与奖励明细 `claimableDetails`，领取前禁止只凭任务 id 确认，描述/奖励未解析时脚本拒绝领取）、`bilibili`（ClientSA 5157 关注奖励）、`reback-login`（回归签到固定项）、`reback-collect`（回归收集奖励 lv=4）、`reback-task`（回归豪礼 TAB4 每日任务 `1039_3_0` 与兑换商店 `1008_20260313_es_2 {i:11}`；`--apply` 会先刷新拥有精灵缓存，兑换精灵/商品仍须另行确认；只读预览每日任务可领项与当前回归养成币/回归精灵币余额，并按 lv=4 官方配置列出货币足够且未兑换的回归精灵（含「SSS精灵任选」），为每项标注 `exchangeType`（`PetOpen` 开启进化 / `PetGain` 直接获得 / `Choice` 任选）、`prereqRaceId / prereqName / prereqOwned / obtainableNow / blockedReason` 与 `exchangeRewardSummary`，并在 `exchangeableGoods` 列出 `CommonEnhancePrize`（指定精灵养成）与 `BatchMaterial`（皮肤碎片*1；金币*7000 禁止兑换）非精灵商品的 `index / name / kind / kindLabel / cost / remainingTimes / requiresPet / comboType / candidateCount / grant / priorityRank`；`exchangeableGoods` 按 `priorityRank` 排序（红星 `index 152` 第 1 优先，预算先覆盖红星限购），金币 `index 155` 被账号规则排除且 `aoqi-reback-exchange-apply.py` 会阻断；兑换消耗回归养成币/回归精灵币，须用户确认后手动选择，脚本不自动兑换、不替用户选择；`--apply` 仅领取每日任务固定奖励）、`reback-skin`（回归豪礼 TAB3 抽皮肤 `r2026tab3lotteryskin`：只读 `1039_1_0` 预览皮肤任选 16 个选项（15 皮肤 + 皮肤碎片*100，含已拥有状态）、代币 `tn`、保底进度 `gc` 与进度奖励 `pb`；Choice 进度奖励预览展开选项（`index 0` 昵称卡 `128:46:1` / `128:2:1`；`index 1/2/3/5/7` 为 `StrengthenCombo 83` 的「放入精灵激活专属星迹」与「聚星精华*50」二选一），并列出背包内候选 raceId 且仍有未点亮专属星迹的 `eligiblePets`；`--apply` 只自动领固定进度奖励 `1039_1_3`，Choice 进度奖励须已批准 `kind:select` 契约与 `--reback-skin-progress-task / --reback-skin-progress-index / --reback-skin-progress-option / --reback-skin-progress-choice`，昵称卡按 FUSION_OR 发 `{id,ch,ci}`，专属星迹精灵分支发 `{id,ch:0,pi,i,bi:0,ci}`（`i` 为未点亮专属星迹链下标，须传 `--reback-skin-progress-pet`，多链时传 `--reback-skin-progress-chain`），补偿材料分支发 `{id,ch:1,pi:-1,bi:0,ci}`；写前校验待领状态、选项名、精灵 raceId 与未点亮专属星迹链，写后回读 `pb[index]` 已领取、待选清空且精灵该链已点亮；抽奖 `1039_1_1` 须显式 `--reback-skin-draw N` 且仅用户点名时使用，单抽消耗 20 代币并回读 `tn/td` 变化；皮肤任选大奖 `1039_1_2` 须已批准 `kind:select` 契约与 `--reback-skin-task / --reback-skin-option / --reback-skin-choice`，写前校验待选次数与已拥有皮肤、写后回读待选清空且所选皮肤已拥有；抽奖、皮肤任选与 Choice 进度奖励三者禁止同批执行）、`qjfk`（年费团队送豪礼，ClientSA 5920：只读 GET 1019_0 `{ai:5920}`，返回禁庭币、每日次数与 6 档开启/领取状态，Material 选项显示可读名称与数量）、`yp-draw`（年费福利中心 TAB1 抽年费 ACT_ID 5906 只读预览抽奖令牌/锦鲤/保底进度，待领 Strengthen 仅标记 `needsSelect`）、`yp-forge`（TAB3 禁忌的试炼熔炉 ActId 5930 只读预览关卡与已领标记）、`yp-preorder`（TAB4 2027年费预约 ACTIVITY_ID 5942 只读预览预约/投票状态，未投票标记 `needsSelect`）、`yp-preview`（2027年费预热副本「禁忌之下，万古缄默」四期宝库 `YPPV2026_Client`，活动键 `yearpaypreview2026`：只读 `1019_0 {ai:5919}` 返回四币余额、今日/累计获取与 16 项宝库限购，并为两项强化商品列出候选目标精灵 `eligiblePets`（组合 43 含未满级元魂槽数量/下标，组合 34 含 `redStarPlan`）；兑换须显式 `--apply --activities yp-preview --yp-preview-task <契约> --yp-preview-plan <index[:qty],...>` 并为强化项重复传 `--yp-preview-target <index:petId[:raceId]>`，目标必须在 `aoqi-owned.json` 唯一命中且为背包精灵、名称与 raceId 非空、raceId 属于官方候选，`guardChoice` 为 `{index}:{商品名}→{raceId} {精灵名}（实例{petId}）`；组合 43 指定精灵单个元魂满级按未满元魂槽顺序预检并发送 `1019_1 {ai:5919,ci,bi,ch:0,pi,x,y:0}`（`y:0` 对应客户端元魂升级），组合 34 指定精灵装备 1 颗红星按官方推荐红星自动选槽并发送 `{ai:5919,ci,bi,ch:0,pi,si,di}`，普通材料批量发送 `{ai:5919,ci,bi,n}`；写前校验目标精灵名称/raceId 与背包实际一致、限购/余额/槽位，写后回读累计兑换数、余额与精灵状态，`writes` 记录目标 `petId/petRaceId/petName/slot/defineId/starName`，失败即停；只支持组合 43/34 与普通材料）。自选奖励（如回归签到第 3 天「指定精灵神运极品」、年费团队送豪礼 Strengthen 档位 2/5「露弥安豪礼2选1」与 Material 档位 3「啾莉亚豪礼2选1」）预览时只列出 `needsSelect`，不会自动领取；只有已完成 `kind: select` 实际状态核验、方案 `propose` 并拿到用户确认原话后，才可显式传 `--apply --activities reback-login --select-task <契约> --select-index <2|9> --select-choice <已确认选项名>`（可加 `--select-race`），或传 `--apply --activities qjfk --qjfk-task <契约> --qjfk-index <index> --qjfk-option <0|1> --qjfk-choice <已确认选项名>`（Strengthen 档位 2/5 还须传 `--qjfk-pet <pet实例id>`，可加 `--qjfk-race`；Material 档位 0/1/3/4 不传 `--qjfk-pet / --qjfk-race`，`--qjfk-choice` 必须包含选项名或参数；Strengthen 领取协议为 1019_1 `{ai:5920, ci, ch:2*option, bi:100+index, pi}`；Material 领取协议为 1019_1 `{ai:5920, ci, ch:选项serverIndex, bi:100+index}` 且不发送 `pi`，写前读取材料库存，写后回读档位 `gained=true` 且所选材料库存增量达到选项数量）；脚本会在连接游戏前调用 `aoqi-op-guard.py step` 校验最终选项名，并在领取前后回读校验，失败即停。除已支持的自选组合外，其它任选仍只标记 `needsSelect`，必须另按 `kind: select` 门禁确认后再操作；脚本相邻请求节流约 1 秒，最后重读状态逐项校验到账；控制台摘要输出 `needsAction` 汇总待处理活动（`failed` / `needsSelect` / `claimable`），结果只写仓库外。回归豪礼共 6 个页签（特权/签到/抽皮肤/每日任务与兑换/收集/特惠商城），检查回归奖励时必须至少包含 `reback-login,reback-collect,reback-task,reback-skin`；任何一项缺失都不能宣称「回归奖励无可领取」。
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
  # 用户确认后兑换+进化/养成/材料（需已批准 kind:select 契约；先不带 --apply 只读预览计划）
  python3 scripts/aoqi-reback-exchange-apply.py --cdp http://127.0.0.1:9333 \
      --items 165,172 --out ../aoqi-reback-exchange-apply.json
  # 年费团队送豪礼 Material 自选（需已批准 kind:select 契约；Material 不传 --qjfk-pet/--qjfk-race）
  python3 scripts/aoqi-activity.py --cdp http://127.0.0.1:9333 \
      --activities qjfk --apply --qjfk-task /tmp/aoqi-task.json \
      --qjfk-index 3 --qjfk-option 0 --qjfk-choice "经验元魂×200" \
      --out ../aoqi-qjfk-apply.json
  # 2027年费预热四期宝库只读预览（四币余额/获取进度/16项限购）
  python3 scripts/aoqi-activity.py --cdp http://127.0.0.1:9333 \
      --activities yp-preview --out ../aoqi-yp-preview.json
  # 用户确认兑换计划后执行（需已批准 kind:select 契约；强化项按目标 petId 重复传 --yp-preview-target）
  python3 scripts/aoqi-activity.py --cdp http://127.0.0.1:9333 \
      --activities yp-preview --apply --yp-preview-task /tmp/aoqi-task.json \
      --yp-preview-plan 0:2,1:5,8:1 \
      --yp-preview-target 0:<petId1>:<raceId1> --yp-preview-target 0:<petId2>:<raceId2> --yp-preview-target 8:<petId3>:<raceId3> \
      --out ../aoqi-yp-preview-apply.json
  # 回归养成币非精灵商品：红星优先（152）；批量材料用 --qty（金币 155 禁止兑换）；指定精灵养成用 --pet-id 或 --pet-race
  python3 scripts/aoqi-reback-exchange-apply.py --cdp http://127.0.0.1:9333 \
      --items 152 --pet-race 7266 --out ../aoqi-reback-exchange-apply.json
  python3 scripts/aoqi-reback-exchange-apply.py --cdp http://127.0.0.1:9333 \
      --items 163 --qty 2 --out ../aoqi-reback-exchange-apply.json
  python3 scripts/aoqi-reback-exchange-apply.py --cdp http://127.0.0.1:9333 \
      --items 147 --pet-race 7266 --out ../aoqi-reback-exchange-apply.json
  python3 scripts/aoqi-reback-exchange-apply.py --cdp http://127.0.0.1:9333 \
      --items 147 --pet-id 101 --apply --task /tmp/aoqi-reback-task.json --user-said "可以" \
      --out ../aoqi-reback-exchange-apply.json
  # 同一商品多个目标精灵批量执行：复用同一个浏览器会话，逐目标重新读快照、刷新拥有状态、门禁与回读校验
  python3 scripts/aoqi-reback-exchange-apply.py --headless --chromium /path/to/chrome \
      --items 154 --pet-ids <id1>,<id2> --apply --task /tmp/aoqi-reback-task.json --user-said "可以" \
      --out ../aoqi-reback-exchange-apply.json
  ```
- 回归商店 `154`（combo84，激活 1 条星迹线）按客户端 `PetAstrolabe.onLightTrace` 语义只适用于非专属星迹链中内圈与外圈均未点亮的目标，请求需带星迹链索引 `i`；`StrengthenComboSetChecker.checkPetIsReachCombo` 未实现 combo84，不能把 `reachCombo["84"]=false` 当作可兑换依据。脚本从 `petAstrolabe.chains` 采集内/外圈点亮状态，写前只选择整条未点亮链并校验 `i`，写后回读该链全部星迹点亮；只有专属星迹未亮或内圈已亮外圈未亮的目标会被阻断。
- 秘密口令（PV 福利口令）统一走 `scripts/aoqi-password-exchange.py`（`PEClient`，活动 `passwordexchange`，社区中心「口令&兑换码」左侧）：只读预览 `--code <口令> --expect type:id:num,...` 读取当前材料库存，不发送任何请求；领取必须显式 `--apply --user-said <用户原话>`，向 XT 命令 `1008_20230113_spw_1` 单次发送 `{pw, ci}`（`ci` 取自 `AQLib.ActUtil.getNewChangeSetId()`），成功回包 `r` 为空/`1` 后读取 `AmountUpdateService.getServerMaterialValue(ci)` 与 `--expect` 每项材料写前/写后库存增量并逐项核对；`-1` 口令错误、`-2` 口令无效、`-4` 已经领取过该礼包；回包超时或回读不一致立即停止并提示可能已领取，禁止自动重试；该协议不是 `CardExtension` 的兑换码 `35_1 {c,p}`。结果只写仓库外。
- 官方回归兑换活动配置核对统一走 `scripts/aoqi-activity-config.py`：从当前页面资源列表定位 `r2026tab4dailytask` 并解析 `ArrayData`，默认与 `scripts/aoqi-activity.py` 的 `REBACK_EXCHANGE_PETS_LV4 / REBACK_EXCHANGE_GOODS_LV4` 逐项比对（名称、页签、价格、限购、`comboType`、候选 raceId、`BatchMaterial` 奖励参数、`PetOpen/PetGain/Choice` 类型与任选数量）；加 `--check` 不一致返回非零，`--js-file` 可离线复算。示例：`python3 scripts/aoqi-activity-config.py --headless --match r2026tab4dailytask --tier 4 --check --out ../aoqi-activity-config.json`；配置快照只写仓库外，禁止把原始 JS 或运行结果提交到仓库。
- 回归兑换商店预览/推荐必须读取 `exchangeRewardSummary` 与每项 `exchangeType / exchangeTypeLabel / prereqRaceId / prereqName / prereqOwned / obtainableNow / blockedReason`：`PetOpen` 只表示“开启进化”（兑换后仍需已拥有前置形态并进入进化面板），`PetGain` 才是“直接获得”，`Choice` 必须展开 `options` 逐项判断；不要把 `PetOpen` 或 `obtainableNow != true` 的商品说成可直接领取/直接获得，也不要只凭商品名和价格推断。`exchangeableGoods` 中 `CommonEnhancePrize` 必须用 `--pet-id`（背包实例）或唯一 `--pet-race` 指定候选精灵，`BatchMaterial` 可用 `--qty`（金币 `index 155` 禁止兑换并在预览与 apply 双重阻断；红星 `index 152` 为最高优先兑换项，预算先覆盖红星），均按 `kind: select` 门禁确认；`Choice` 任选仍不支持写操作。推荐前拥有缓存不可用、类型为 `unknown` 或任选无可获取项时必须停下说明，不得给结论。规划脚本只输出仓库外 JSON，兑换仍需用户明确确认并走 `kind: select` 门禁。
- 精灵升级接口（已实测，封装入口 `scripts/aoqi-cultivate.py`）：先 `PetExpPoolService.getInfo` 等待回调就绪，用 `getMyExp` 读经验池；`PetExpPoolService.levelUp(petId, type, cb)` 的 `type` 为 `"one"` / `"ten"` / `"max"`，等待回调后用 `getMyPets` 与再次 `getInfo` 回读等级、战力和经验池消耗。
- 经验果转经验池接口（封装入口 `scripts/aoqi-cultivate.py --op exp-convert`）：`PetExpPoolService.switchExp(cv, cb)` 对应 XT `2_45_1`，payload `{cv:"177:11#731:11"}`（`materialId:count` 用 `#` 连接）；单颗经验值取 `scripts/data/experience-fruits.json` 的 `switchExp`（来自 H5 客户端 `ItemSwitchExp`）；等待回调后回读 `getMyExp` 与全部经验果库存。
- 批量调用要控制节奏（相邻请求至少间隔约 1 秒），避免服务端限频导致回调超时；创建、删除、切换类操作不要拿来试探。
- 接口目录过期或服务有变动时，用 `python3 scripts/aoqi-api.py dump-catalog` 从运行中的页面重建 `docs/data/aqlib-api.json`，再按推送流程提交。目录只含公开方法名与事件常量，调用结果和账号数据不入库。
