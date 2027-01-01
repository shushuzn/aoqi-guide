# 账号操作与接口

返回主文档：[SKILL.md](../SKILL.md)

逐脚本的接口协议、参数、写操作约束与对应测试统一维护在 [脚本与目录索引](scripts-index.md)；本文件保留账号状态采集、操作门禁与接口调用的通用口径。

## 拥有精灵与缓存刷新

- 判断账号拥有哪些精灵：只用现成 `scripts/aoqi-scan.py` 及其缓存 `aoqi-owned.json` / `aoqi-own-pool.json` / `aoqi-own-panels.json`，不要手动翻背包；新增模型后不需要重新登录账号，刷新候选池与实际面板用：
  ```bash
  python3 scripts/aoqi-scan.py --regen-pool
  # 无头模式加载较慢时可加 --ready-timeout 120 等待游戏框架就绪，精灵数据慢可加 --scan-attempts 30
  ```
- `aoqi-scan.py` 默认 `--need owned,pool`：只读背包 + 仓库列表并更新拥有清单/候选池，跳过仓库逐只 `viewSinglePet` 详情；`--need cards` 补昵称卡，`--need panels --panel-sids <sid,...>` 定点补抓面板，未请求的缓存域保留旧值。
- 不确定刷新什么时用 `python3 scripts/aoqi-refresh.py --need owned,pool,panels --panel-sids 321581 --check` 查看新鲜度与最小命令；领取/选精灵前用 `scripts/aoqi-preclaim-refresh.py` 只刷新拥有身份字段（
  `refreshScope=["owned"]`），保留旧面板与昵称卡。
- 百变阵 9 槽最多 7 个有效位（服务端只接收 7 只），不得构造或尝试 8/9 人阵；`aoqi-newbietraining.py` 写阵前校验超过 7 只直接报错。账号扫描记录背包宠物的契约关系 `summonerId / summonerRaceId / summonedId`；候选池必须同时纳入背包 `bag=pack` 与仓库 `bag=vip` 的全部拥有精灵（排除 `summonerId>0` 的契约兽），禁止只扫描/只计算背包；候选池 JSON 的 `warehouse` 字段标注“仓库，需取回”，仓库精灵照常参与求解/搜索。命中仓库精灵时，写阵前用 `scripts/aoqi-pet-move.py --direction pack --pet-id <实例id>` 取回背包并重扫（背包满时先用 `--direction storage` 把其他精灵放回仓库腾位）；确认 `validate_lineup` 仍严格拦截仓库精灵直接上阵。存在合法背包配对时本地求解/确认用 `--summon-pair` 补入并保持 7 人阵。
- 检查保存的账号凭据用 `python3 scripts/aoqi-scan.py --check-credential`：只读校验默认仓库上级 `.aoqi-login/account.json` 字段/权限并试换 `h5_auth_sid`（默认路径缺失时自动从旧仓库内 `.aoqi-login` 复制迁移），不启动浏览器、不扫描、不写缓存。
- 所有账号脚本共享一个常驻登录会话：`scripts/aoqi-session.py` 在仓库外 `.aoqi-login/profile` 启动持久化无头 Chromium，换取一次 `h5_auth_sid` 并暴露 CDP（默认 `http://127.0.0.1:9333`）。`AQLibClient` 与 `aoqi-scan.py` 会自动 `ensure`，复用同一页面；`--headless` 也复用该共享无头会话，不再每个脚本单启浏览器或重复换会话。`AOQI_CDP` 可覆盖地址，但远端地址不可用时不会误拉起本地会话。跨进程文件锁保证同一时间只有一个脚本操作共享页面。
  查看/停止/手动确保会话：`python3 scripts/aoqi-session.py status|ensure|stop`。**账号操作结束、本轮回复结束或会话结束前必须运行 `aoqi-session.py stop` 关闭常驻登录，禁止把无头会话留在后台占用账号（否则其他设备无法登录）；常驻进程另有 120 秒空闲自动关闭兜底，脚本持锁期间不误关。**浏览器进程异常退出后下一次 `ensure` 或脚本调用会自动重建；浏览器用户目录权限保持 700，会话文件与日志位于仓库外 `.aoqi-login`。
  无头模式未指定 `--chromium` 时按 `AOQI_CHROMIUM` → `/usr/local/bin/chromium` → 系统 Chromium 回退，启用 SwiftShader 并预检 WebGL，
  等待 `SocketClient._socketServerClient` 连接就绪后才查询接口；CDP 页面加载卡住时会检查 WebGL 是否可用并区分连接未建立状态。

## 外部攻略阵容与目标前置核对

- 外部攻略/视频/OCR 得到的精灵名单，先写入仓库外 JSON（字符串数组，或 `{name,raceId,slot}` 对象数组/含 `lineup` 或 `pets` 的对象），用只读脚本逐只核对；禁止凭名称子串或印象直接下“形态不对 / 缺失 / 不能用”的结论：
  ```bash
  python3 scripts/aoqi-lineup-audit.py --lineup-file ../guide-lineup.json --target-race <raceId> \
      --owned ../aoqi-owned.json --out ../aoqi-lineup-audit.json
  ```
  也可用 `--names "完整官方名,简称"`；`--target-race` 可单独运行。
- 输出 `lineup[].resolution` 与 `availability`：`pack_ready`（背包可用）、`warehouse_needs_retrieve`（仓库已拥有，按游戏内取回背包后即可上阵，`availabilityMessage` 会注明不是未拥有或不能用）、`not_owned_exact`（快照未找到该官方形态，先核对获取方式/前置，不能断言形态不对）、`ambiguous_name`（名称匹配多个官方形态，必须补完整官方名或 raceId 待核对）、`unverified`（未匹配，待核对）。仓库与背包实例以 `instances`/`packInstanceIds`/`warehouseInstanceIds` 给出；`resolution=race_id_conflict` 为名称与输入 raceId 冲突，不得据任一方下结论。
- `target` 仅按官方 `docs/data/pet-evo-config.json` 的 `requiredRaces` 给出目标前置及各自 `availability`（`allRequiredOwned` 表示已拥有，包含仓库；`allRequiredInPack` 表示前置都在背包），与 `lineup` 分开；攻略阵容中的精灵不得当作目标前置，也不得把攻略阵容需求混入目标前置汇报。目标 raceId 不在官方进化配置时 `target.configured=false`，不推断前置。
- `scripts/aoqi-challenge-strategies.py` 的官方阵容分析同样输出 `availability`/`warehouseNeedsRetrievePets`；`warehouse_needs_retrieve` 和 `formationUsable=true` 表示已拥有、按 `accountFormation.moveToPack` 取回背包后可用，不能写成缺失或不能用。

## 不知道下一步做什么 / 下一步建议

- 不得凭上轮回复或旧预览列下一步（如旧快照显示回归收集可领、实时刷新后已领完）；先按需刷新只读快照（均输出仓库外）：
  ```bash
  mkdir -p ../.aoqi-tmp
  python3 scripts/aoqi-activity.py --out ../.aoqi-tmp/next-step-activity.json
  python3 scripts/aoqi-daily.py --op info --out ../.aoqi-tmp/next-step-daily.json
  python3 scripts/aoqi-vipgift.py --op info --out ../.aoqi-tmp/next-step-vipgift.json
  python3 scripts/aoqi-urc.py --op info --out ../.aoqi-tmp/next-step-urc.json
  python3 scripts/aoqi-longtingxunli.py --op info --out ../.aoqi-tmp/next-step-ltxl.json
  python3 scripts/aoqi-lingchuwen.py --op info --out ../.aoqi-tmp/next-step-lingchuwen.json
  python3 scripts/aoqi-eternalbattlefield.py --op info --out ../.aoqi-tmp/next-step-ebf-info.json
  python3 scripts/aoqi-eternalbattlefield-shop.py --out ../.aoqi-tmp/next-step-ebf-shop.json
  python3 scripts/aoqi-next-step.py \
    --activity ../.aoqi-tmp/next-step-activity.json \
    --daily ../.aoqi-tmp/next-step-daily.json \
    --vipgift ../.aoqi-tmp/next-step-vipgift.json \
    --urc ../.aoqi-tmp/next-step-urc.json \
    --ltxl ../.aoqi-tmp/next-step-ltxl.json \
    --lingchuwen ../.aoqi-tmp/next-step-lingchuwen.json \
    --ebf-info ../.aoqi-tmp/next-step-ebf-info.json \
    --ebf-shop ../.aoqi-tmp/next-step-ebf-shop.json \
    --out ../aoqi-next-step.json
  ```
- `aoqi-next-step.py` 只读取上述标准只读预览文件（仓库外），默认拒绝超过 30 分钟、缺少可解析时间戳、schema 不匹配或 `ok` 非 true 的快照；`--max-age-minutes` 必须为有限正数（拒绝 `nan`/`inf`/`0`/负数），复用公共时间戳与上限校验。`freshness`/`staleSources`/`errorSources`/`missingSources` 标明来源是否被采用；任一来源内层结构畸形（非对象/非数组/字段类型错误）按 fail-closed 记入 `errorSources` 与 `warnings`，不再静默当作空结果；`ltxl.summary.open`、`lingchuwen.summary.complete`、每日/每周活跃奖品 `claimable`、VIP `weekly/monthly.canClaim`、龙庭积分奖励 `eligible/claimed` 必须为布尔，战场 `buffIds` 元素必须为整数，缺失或类型错误均按畸形阻断；活动 `claimable` 同时兼容索引数组与计数标量，`ok=false` 或 `available=false` 的已结束/未开放活动不产出建议；永恒战场商店按当前账号禁换策略过滤商品与选项，并复核 `snapshot.ok`/`after.ok`、`forbidden`/`unlocked`/`remaining`/`cost`/`costCurrency=4:3237`、`currency` 余额与 `maxAffordableQty`，`after.ok=false` 不作为可兑换来源。每条可执行步骤带只读 `suggestedCommand`（不含 `--apply`）。活跃福利按固定/自选拆分 `urc:claim`/`urc:select`，龙庭巡礼只报可领积分档 `ltxl:claim-score`，全民挑战·温仅在未通关且今日有剩余胜场时给出下一阵 `lingchuwen:fight:<stage>`；`aoqi-activity.py` 只读摘要可加 `--active-only` 过滤 `available=false` 的已结束/未开放活动并输出 `filteredUnavailable`，原始结果 JSON 仍保留条目；`aoqi-refresh.py` 同步养成档案 `panels.json`/`meta.json` 双写失败时回滚 `panels.json`。尽量在回复前重新刷新，不能把空 `nextSteps` 解释为账号完全没有待办。
- 回复时直接按 `nextSteps` 排序先给 `recommended`（第一条），不要只列一堆选项让用户自己挑；涉及自选/兑换仍按 `kind:select` 先核对实际养成并给唯一推荐；未提供或过期的来源不得写入下一步。
- 永恒战场关卡若在 `../.aoqi-ebf-attempts.json` 中登记为 `lastResult=failed`，汇总器只写入 `blocked`（含 `bossHp`/`damage`/`damagePct`/`damageGap`），不会把该关卡列入 `nextSteps`；尝试记录损坏、schema 不符、关卡键无效、条目不对象或 `lastResult` 非 `failed` 时输出 `warnings` 并同样阻断该关卡，先修复记录或按伤害缺口换阵补强，用户明确要求重试时才允许 `--allow-retry`。战役名称按 `campaignId` 匹配，不误用其它战役名称。

## 未包装接口与执行阻塞修复

账号操作发现目标活动、商品或写接口尚无仓库标准包装时，不得用 `aoqi-api.py eval`、临时脚本、手动协议调用或 GUI 点击绕过包装发送写请求；应自行判断并直接补齐所必需的最小标准包装（脚本、离线测试、索引与文档，按需更新 `Makefile` 与 `CHANGELOG`），无需等待用户另行确认或单独下达改进命令。补齐后运行 `make check`，有 diff 必须提交并推送 `origin/main`，再按原账号操作命令的写入门禁继续（需要用户确认原话的写操作仍以原命令为准）。执行中若现有标准包装自身阻塞当前操作（如生成 JS 语法错误、请求字段构造错误、写后判定缺陷），同样立即做解除阻塞所需的最小修复并补齐测试与文档，通过 `make check` 后提交推送再继续原操作，不得停在报错等待用户另行确认。不得借修复之名顺手改动无关接口或攻略内容。

## 账号操作门禁（点击前必做）

任何账号 GUI / 写操作前，把用户原话要点写成任务契约 `/tmp/aoqi-task.json`（仓库外），先通过门禁：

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
python3 scripts/aoqi-op-guard.py check-exchange --task /tmp/aoqi-task.json --user-said "确认兑换…"
```

- **已验证结论与排除台账**：已确认不可行的方案、已刷满仍败的阵容、已确认硬约束不得原样重试或重复验证；行动前先查既有结果、战报与仓库外尝试台账，命中已排除路径直接换用未验证方案；新确认的通用硬约束立即落入全局写前校验、回归测试和规则文档。神裁探秘刷满同阵次数仍败的阵容写入 `--out` 同目录 `.aoqi-challenge-attempts.json`（可用 `--attempt-ledger` 指定，必须仓库外），后续同塔同层同阵容写前阻断。
- **关键节点才输出可见进展并继续推进**：仅在真正的关键节点输出带耗时的中间进展，包括资源或进度实质变化、写操作成功/失败、阶段完成、确认的方案、明确阻塞/异常与待定事项；格式为 `关键进展：<结果/关键数值变化>（耗时 X.XXs）`，耗时优先取输出 JSON 的 `timings.totalSec`。**单次只读查询、单次尝试、无变化的状态刷新、连续同类操作和常规中间步骤不是关键节点，不得逐步播报或逐条发进度，应合并到下一个关键节点一次性输出**。**关键节点必须立即向用户发出可见的进展消息，不得只在工具调用、日志或内部推理里继续执行而零输出**。**汇报进展不是最终结论，禁止只输出进展后停止**：必须继续执行下一步可执行操作；有冷却/等待窗口时等待到可执行时点后继续，不得把进度汇总当结束；只有目标全部完成，或全部剩余路径已被外部条件/规则/用户确认门禁真正阻断时，才可输出最终结论并结束，并说明已尝试路径与所需条件。
- `evolve` / `challenge`：`entry` 必须是 `["精灵图鉴", "获得方式", "挑战"]`，不找其它活动入口；截图/提示写“请前往活动页领取”而用户未点名具体页面时，先停下询问入口。
- `nurture`：养成无需用户逐项点名，可按通关或培养需要执行升级、星神、天赋等必要养成；`entry` 不得含年费福利或其它活动。
- `claim`：`entry` 必须是用户明确点名的具体页面并写入 `user_named_pages`；截图只写“活动页”这种泛称时先停下问具体入口，不得自行找。
- 笼统「领取奖励 / 检查可领取清单」先做全量只读汇总：`aoqi-activity.py` 默认全活动（含 `reback-memory` 回归豪礼 TAB1 回忆奖励 `1039_5_0/1`、回归签到/收集/每日任务/抽皮肤等）、`aoqi-arena.py --op claim-once`、`aoqi-vipgift.py`、`aoqi-daily.py` 等；列出全部可领固定奖励及已领状态后再执行，禁止只凭最近上下文领一个活动。回归回忆奖励 `reback-memory` 按 `pb` 逐项领取 `1039_5_1 {index, ci}` 并重读 `pb` 确认。
- **领取内容禁止笼统命名**：计算领取内容/可领奖励/活动兑换方案时，必须把奖励配置的 `mcds` / `prizes` / `simpleParams` 逐项解析为“物品全名×数量”；自选必须列全全部选项及数量，精灵类必须合并背包（`bag=pack`）与仓库（`bag=vip`）核对是否已拥有并注明背包占用；随机类必须列全奖池物品或逐项标注随机；禁止只写“通用养成”“自选礼包”“成团奖励”“以领取弹窗为准”或带“等”的省略清单，禁止把活动文案原样当作具体领取内容。
- 只读检查汇报只列未领取、仍可兑换、仍可操作、未完成项及差额；已领取、已换完、已售罄、已完成项目不逐条罗列，只报汇总数量。`aoqi-activity.py` 的 `yp-preview` 汇总只输出 `exchangeableGoods`（及 `soldOutGoodCount` 等计数），不输出全量 `goods`；`reback-task` 的已拥有目标精灵标记 `targetOwned=true` 且不进入 `needsAction` 或兑换规划推荐；无待办时只说明无。
- `select`：任选/自选奖励必须用该类型，不能用 `nurture` / `claim` 绕过；`entry` 与 `user_named_pages` 必须是用户点名的具体页面，弹窗标题写入 `subpages`。先只查看候选页面，不得点击「选TA」「确定」「确认领取」；核对账号实际养成状态后直接给出具体推荐选项及依据，不得只列多个候选或把选择推回用户，并记录方案：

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

- 方案必须先发给用户；只有收到用户明确确认的原话后，才用 `aoqi-op-guard.py propose` 记录候选、再 `approve --user-said "用户确认原话"` 并 `step --surface "选TA：候选名称"`。`step` 对「选TA / 确定 / 确认领取 / 兑换 / 提交」校验方案已确认且
  `surface` 为具体选项名。
- **兑换必须在写请求前获得用户明确确认**：所有消耗货币/代币/道具兑换商品或皮肤的脚本（`aoqi-s4-shop.py`、`aoqi-league-shop.py`、`aoqi-monthly-welfare.py`、`aoqi-eternalbattlefield-shop.py`、`aoqi-qualifying-shop.py`、`aoqi-reback-exchange-apply.py`、`aoqi-stargod-exchange.py`、`aoqi-exchangecenter-shop.py` 与 `aoqi-petskin.py --op exchange`）写前统一调用 `check-exchange --task <契约> --user-said <本次用户原话>`；`aoqi-activity.py` 四期宝库 `yp-preview` 走 `step --surface "兑换：…"` 同一套已批准方案校验。规则：任务必须 `kind:select`、`state_check.verified=true`（fields 可含余额/限购/库存/代币/持有）、`proposal.status=approved`、每个槽位唯一具体选项；`proposal.user_confirmation` 与本次 `--user-said` 必须完全一致，且必须是明确肯定原话（含“确认/确定/同意/批准/选择/选/换/兑换/买”）；“继续/可以/好/行/嗯/全部改进/你看着办”等泛泛回复、泛称“继续完成S4”、否定/取消词（不换/不兑/取消/暂不/算了等）、未批准方案或缺少状态核验一律拒绝；`approve` 同样拒绝把泛泛回复写成确认原话。禁止自动兑换、补兑、顺手兑换或批量兑换。
- `aoqi-owned.json` / `aoqi-actual-panels.json` 只覆盖拥有精灵与六维面板，不含源兽/元魂/星神等级；不得用 `claim` / `nurture` 绕过 `select`，不得把攻略推荐 `rec` 当作账号当前养成；必须先点「选TA」「确定」再补方案的做法被禁止。
- 每日签到任选奖励走 `scripts/aoqi-daily.py --op select`：先只读列出待选档位与官方选项（`ch` 下标/raceId/名称/`po`/`pg` 占位与 PetOpen 前置状态），确认方案后 `--apply --user-said` 同时提供 `--select-index <serverIndex>`、选项定位（`--select-race/--select-option/--select-choice`，`--select-option` 与 `--select-race` 可组合）与 `kind:select` 任务契约 `--select-task`；第 1/3/5/7/9 天发送 `1019_1 {ai,bi,ch,ci}`，固定奖励发送 `1019_1 {ai,bi,ci}`（全部 1019_1 回调接收 `(resp, ci)`，按官方 `ClientSA.requestR` 用 `ActUtil.getNewChangeSetId()` 生成 `ci`），选项已 `po`/`pg` 已开启/已获得或 PetOpen 前置未满足时阻断；PetOpen/PetGain 写前实时读取背包+仓库刷新拥有缓存（拥有快照轮询等待 `PetDataService.petPackageDate` 就绪后重试读取背包，超时仍失败零写入中止）（`--owned-cache`，快照读取失败零写入中止），PetOpen 按官方 `pet-evo-config.json` 的 `evoType`：`1/3` 直接新获得发送 `1022_1 {pi:-1,ch:0}`，`2` 必须已有前置实例（实时快照自动选或 `--select-prereq-id` 指定）并发送 `1022_1 {pi:<前置实例>,ch:1}`；`1019_1` 后串接 `1022_1` 完成实际获得，写后要求 `bX.oo`、目标 `pg=true` 且实时背包/仓库出现目标 raceId；PetGain 直接获得不发 `1022_1`，写后同样校验 `pg=true` 与实时持有；第 2/4/6/8/10 天官方走 StrengthenCombo 神运极品面板，神运极品选项需 `--select-pet-id <背包实例 id>`（`1019_1 {ai,bi,ch:0,pi,ci}`），材料补偿为 `{ai,bi,ch:1,pi:-1,ci}`，写前校验目标 `reachCombo` 明确为 `false`（缺失/`null`/校验错误阻断），写前校验契约 `step --surface "选TA：<选项名>（<目标精灵名> id=<petId>）"`（普通选项为 `选TA：<选项名>`），写后回读 `bX.oo` 与 `checkPetIsReachCombo` 必须为 `true`；`--op claim` 不得发送 `ch`。
- 活跃福利 TAB1 签到送福利自选走 `scripts/aoqi-urc.py --op select`：`1019_0 {ai:5606}` 只读读取 `ld`/`bN.oo`，第 2/7 天 SSS 精灵任选按官方 16 项池匹配 `ch` 与 raceId，已拥有目标阻断；确认方案后用 `--select-day 7 --select-race <raceId> --select-option <ch> --select-choice <选项名> --select-task <契约> --apply --user-said <原话>`，写前实时刷新背包+仓库，`1019_1 {ai:5606,bi,ch,ci}` 写后回读 `b<bi>.oo=true` 并串接 `1022_1`，写后校验实时背包/仓库出现目标 raceId；`PetGain` 不发 `1022_1`；结果只写仓库外。
- 每次进入新页面或点击新入口前都要跑 `step`；返回非 `0` 立即停止操作并汇报，不得继续点击或关闭无关页面试错。走错页面立即停止汇报，不得乱点翻页掩盖。
- 出现“用户名在其他地方登录 / 连接被断开 / 一股神秘力量将你带出”等掉线提示时，立即停止操作，不自动重登抢号。
- 账号养成无需用户逐项点名，可按通关或培养需要自主执行升级、星神、天赋等必要养成；不碰年费福利或其它活动；优先走游戏接口完成，写后回读并汇报战力与消耗。

## 源兽神觉状态与帕累托选择

- 神源兽任选先用只读接口采集账号实际状态，不得写 `aoqi-owned.json`、`aoqi-actual-panels.json` 或攻略推荐 `rec` 充当实际核验来源：
  ```bash
  python3 scripts/aoqi-source-scan.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-source-state.json
  python3 scripts/aoqi-source-pareto.py --state ../aoqi-source-state.json \
      --candidate-count 68 --out ../aoqi-source-pareto.json
  ```
- 扫描默认只查最新两个时代 `[灵初]`、`[神运]`：背包精灵只读 `petSacredEquipment`，仓库先按名字过滤时代，再逐只 `viewSinglePet` 读取详情，相邻请求约 1 秒节流。
- 升阶规则按游戏实际规则：`1→2`、`2→3`、`3→4`、`5→6`、`6→7` 需要同名神源兽；`4→5` 消耗潜能果 + 神觉水晶，不需要同名源兽；满阶不再提升。同名源兽收益只算到下一阶，不把仓库同名全部计入单次提升。
- 帕累托目标向量由账号实际状态生成：下一阶即时战力增量、可受益精灵最高当前战力、背包可受益精灵最高战力、可受益精灵数、剩余同名源兽升阶缺口、下一阶是否无需神觉水晶；先求非支配前沿，再按主力战力优先排序。
- 候选池按活动实际数量取在线配置顺序；候选池与算法只输出到仓库外本地文件，禁止提交账号状态或具体求解结论。

## 红色星神状态与帕累托选择

- 红色星神任选先用只读接口采集账号实际星神状态，禁止用精灵池或攻略推荐表代替账号养成状态：
  ```bash
  python3 scripts/aoqi-stargod-scan.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-stargod-state.json
  python3 scripts/aoqi-stargod-pareto.py --state ../aoqi-stargod-state.json \
      --out ../aoqi-stargod-pareto.json
  ```
- 扫描只读 `PetDataService.getMyPets` / `viewSinglePet` 的星神槽位、`StarGodItemService` 的星神条目与库存及官方推荐，只查最新两个时代。
- 装备规则：只允许穿戴金色及以上星神（品质 >= 5），紫色及以下直接阻断；普通红星不能进万变格；已装备同类星神时只能替换同类槽；当前没有该类型时可替换任意低品质普通槽或放入空槽；职业排除与唯一限制同样生效。替换沿用槽位等级，空槽新装按 1 级。
- 帕累托目标向量由账号实际槽位与官方推荐缺口生成：可受益精灵最高当前战力、最高战力可受益精灵的即时星神战力增量、背包可受益精灵最高当前战力、扣除库存后的推荐红星缺口数、账号内任意可受益槽位的即时增量；候选池默认取非限定普通红星（按 `defineId` 排序），可使用 `--candidate-count` 或 `--candidate-ids` 限定。

## 背包与仓库按时代整理

- 仅在用户点名要求整顿时使用；先只读预览、确认数量与容量，再显式 `--apply`：
  ```bash
  python3 scripts/aoqi-pet-organize.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-pet-organize-dryrun.json
  python3 scripts/aoqi-pet-organize.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --apply --out ../aoqi-pet-organize-result.json
  ```
- 默认目标时代 `[灵初]`、`[神运]`：把背包中非目标时代精灵经 `PetDataService.sendPet2Storage` 放回仓库，再把仓库中目标时代精灵经 `PetDataService.sendPet2Package` 取回背包；不调用
  `PetWarehouseService.sendPetToPackageWithNoPanel` 自动替换满包精灵。
- 背包预计数量超过容量直接拒绝，有租赁精灵直接报错停止；相邻请求约 1 秒；转移结果只写仓库外本地 JSON。

## 接口查询与调用（aoqi-api.py）

- 查游戏服务/方法/属性/事件常量先查 `docs/data/aqlib-api.json`，不临时写探测脚本：
  ```bash
  python3 scripts/aoqi-api.py list --filter <关键词>
  python3 scripts/aoqi-api.py list --methods --filter <关键词>
  python3 scripts/aoqi-api.py describe <Service> [method]
  python3 scripts/aoqi-api.py events --namespace <XxxEvent>
  ```
- 实时调用走 `call <Service>.<method> [参数...]` 或 `get <Service>.<property>`；事件回传方法用 `--event <事件名>`；默认经 `--cdp http://127.0.0.1:9333` 或 `AOQI_CDP` 复用登录页，`--headless`
  会重新换会话并可能顶掉登录，非必要不用。
- 无头页面卡在“100% 正在加载游戏”时先看正文/加载资源与当前本地时间：夜间停服从凌晨 02:00 开始；只有正文出现“夜已经很深了 / 探险时间”或加载 `closed/closed*.mix` 才判停服；02:00 前按页面加载/会话/网络异常诊断，不直接判停服。
- 只读查询可直接做；改变账号状态的接口（放生、转移、治疗、上阵、领取、购买、养成写操作等）必须用户点名后才可调用，只执行点名的养成项，不主动翻活动接口。
- 批量调用相邻请求至少间隔约 1 秒，避免服务端限频导致回调超时；创建、删除、切换类操作不要拿来试探。
- 接口目录过期或服务有变动时，用 `python3 scripts/aoqi-api.py dump-catalog` 从运行中的页面重建 `docs/data/aqlib-api.json` 并提交；目录只含公开方法名与事件常量，调用结果和账号数据不入库。
- 未引用/新增 AQLib 服务统一走 `scripts/aoqi-service-content.py`：`list` 列出服务与脚本引用状态，`describe` 查看参数，`call` 调用方法；目录全部 99 服务/1909 方法在 `scripts/data/aqlib-service-policies.json` 中有逐方法显式策略（read/write_guarded/blocked），`list` 校验覆盖率必须 0 遗漏并支持 `--policy <清单>`；只读方法可直接调用，写方法必须带 `--apply --user-said --task <契约> --verify-method <只读回读方法>`，写前后回读校验，年费/充值/商城/改名等高风险写按策略阻断，回调式方法可加 `--await-callback`；接口目录或服务变动先用 `scripts/aoqi-service-policy-sync.py --out <仓库外>` 审计漂移并核对 `scripts/data/aqlib-service-policy-review.json` 高风险逐方法复核清单，`--apply --user-said` 才重建策略；不得再用 `aoqi-api.py eval` 临时绕过。
- 最近三批及 allscene 未包装活动入口统一走 `scripts/aoqi-activity-extended.py`（清单 `scripts/data/activity-extended.json`）：`list` 查 35 个入口分类与协议（含 `bucket=allscene` 的 1 月通行证 `novemberpass`，主活动 5983，状态 `1008_20230928_txz_1`，免费档 `1019_1 {ai:5983,bi=档位-1}` / 一键 `1019_4 {ai:5983,name:oneKeyGet}`；最近 `lingchudiamonddante`(5954)、`lingchublackdante`(5963)、`sssxingjiangchallenge`(5945) 在此扩展清单开放 `1019_0` 只读状态，付费一键开启不自动发送；`lingchublackdante`/`sssxingjiangchallenge` 免费挑战走 `scripts/aoqi-lingchu-challenge.py`，全部通过后走 `scripts/aoqi-claim-apply.py` 的通用进化门禁）；可能仍在期未包装入口用 `scripts/aoqi-activity-live.py` 读取官方 ActivityService 实时状态分流，未拿到实时结果保持 pending，不猜测可参与；`make coverage-refresh` 可自动刷新官方活动快照并重算覆盖；`info` 只读/`apply` 固定档位写入；13 个免费/只读入口开放，22 个年费/付费/商城/展示入口只登记元数据并阻断自动读写，写操作必须 `--apply --user-said`、重读回读并输出仓库外。
- 官方 `activityconfig.json` 全量入口用 `scripts/aoqi-activity-coverage.py --config <快照> --out <仓库外>`（或 `make coverage-check`）审计归属：742 个唯一入口逐一归为 `extended`/`dedicated`/`reference_only_unwrapped`/`archived_unwrapped`，`dedicated` 只认 `scripts/data/activity-wrappers.json` 显式登记且校验脚本/协议/命令/操作/测试存在；最近三批日期桶未全覆盖即退出码 1；最近 6 批与旧全场景未包装入口单列 `possibleActiveUnwrapped`，可用 `--state-file` 接入实时可参与状态、`--strict-possible-active` 严格失败；历史/旧全场景入口只登记归档，不启用自动读写。`make policy-sync-check` 可复核策略与目录同步。
- 回归兑换商店做兑换建议前先运行 `scripts/aoqi-reback-exchange-plan.py`（读取 `aoqi-activity.py` 预览与 `aoqi-owned.json`，输出仓库外规划 JSON），按图鉴评分、前置已拥有和预算比较可行组合；目标精灵已拥有（`targetOwned`）或任选选项已拥有时不进入候选/推荐，按阻断项处理；不得用“直接获得优先于进化”替代战力比较，展示方案时标明前置是否已拥有、消耗币数与剩余币数。候选名单/价格/限购必须以当前官方活动 JS 实时核对（`scripts/aoqi-activity-config.py --js-file/--url --check` 或 `aoqi-reback-exchange-apply.py` 内置的实时配置门禁，不一致直接阻断预览/兑换并先同步 `scripts/aoqi-activity.py` 静态表），历史 `aoqi-activity-config-live.json` 只是当次快照，禁止当作当前名单依据。展示回归兑换方案必须给具体内容：精灵类逐只列出名称/raceId、前置拥有状态、花费与剩余；养成币 `CommonEnhancePrize` 逐项列出具体给哪只精灵、当前缺口与目标状态（同方案精灵币兑换的新精灵需标注“兑换后使用”），不得只给“满星×N/满级×N”等类别与次数；清单基于最新培养快照，没有具体精灵对象的养成币汇报视为违规。
- **计算范围与全量口径**：只要求计算当前兑换奖励时，只按当前余额和当前可兑换项计算；不得擅自把未领取任务奖励计入可用余额，也不得主动输出剩余任务/全部完成后的总上限，除非用户明确要求。任何拥有、候选、养成目标、兑换与消耗统计必须合并背包（`bag=pack`）与仓库（`bag=vip`），禁止只计算背包或把仓库精灵排除；仓库精灵计入数量并标注“仓库，需取回”。背包与仓库互转已有标准包装 `scripts/aoqi-pet-move.py`（`--direction pack|storage`，`--apply --user-said` 写入并回读）：满包先 `--direction storage` 腾位再 `--direction pack` 取回，不得写成需要手动腾位或无法处理。
- 永恒战场普通关卡/周挑战走 `scripts/aoqi-eternalbattlefield.py`：普通关卡单次失败即停（结果写入 `stopAfterFailure=true`、`damagePct`、`damageGap` 与 `failurePolicy`），并在仓库外默认记录 `../.aoqi-ebf-attempts.json`；失败后同关卡再次 `--apply` 未带 `--allow-retry` 直接阻断，只有用户明确要求重试才可放行。禁止自动连续重试或自动切换增益连打，先向用户汇报 Boss 血量、伤害占比与缺口，换阵容或补强后再挑战；周挑战按周进度累计，不能与普通关卡混用重试策略。
- 所有兑换商店（回归兑换、排位商店、月福利中心、联盟商店、永恒战场商店、2027年费预热四期宝库）统一遵循 `scripts/aoqi-exchange-policy.py` 的账号级禁换规则：金币、金豆、皮肤碎片、高级皮肤碎片（`4:3262`）、神觉水晶、神觉源灵（`4:3091`）、聚星石（`4:2076`）、聚星结晶（`4:2077`）、聚星精华、源兽碎片（`4:1359`）、炫彩喇叭（`4:718`）、经验元魂、元魂觉醒碎片、经验果、潜能果、微灵星元、拓星精华、永恒战勋、亲密度道具（鲜花，材料类型 `19:` 按前缀全量拦截，含永恒誓言 `19:4`、心之花语 `19:3`、谢谢你鲜花 `19:7`、倾世玫瑰 `19:21`、绝世流星 `19:22`、蓝羽鲜花 `19:43`，并兼容 `永恒誓言`/`心之花语`/`倾世玫瑰`/`绝世流星` 及 `*鲜花` 名称后缀；按奖励名称与材料 key 判定，经验果读取 `scripts/data/experience-fruits.json` 全量材料 key 并兼容名称后缀，不绑定商店 index）；回归预览会排除禁换商品、各商店规划阶段硬阻断并在总览/商品条目标记 `forbiddenReason`；Choice 商品按任选项判定，禁换项写入选项级 `forbiddenReason` 并在规划阶段阻断所选选项，仅全部选项禁换时整项阻断（如皮肤允许、皮肤碎片选项禁用），强化类商品的可选材料兜底项不误伤；回归红星（152）优先。兑换商店遵循「精灵、养成、材料」顺序，材料类奖励（`BatchMaterial`/`Material`）必须在同货币其他非材料奖励全部兑换完后才能兑换，不得先用货币买聚星石等材料。兑换商品 `exchangeType` 取官方商店 `simpleParams` 的 `PetOpen`/`PetGain`/`Choice` 口径；`PetOpen` 再按官方 `docs/data/pet-evo-config.json` 的 `evoType` 区分：`evoType=1` 仅直接新获得；`evoType=3`「新获得或进化」有已拥有前置时优先用已拥有前置实例 `1022_1 {pi:<前置实例>, ch:1}` 放入进化继承，无前置时才用 `1022_1 {pi:-1, ch:0}` 直接新获得；`evoType=2`「仅放入进化」必须使用已拥有前置并 `ch:1` 进化。只读预览的 `directNew` 按是否已有前置区分，已有前置的 evoType=3 归入进化可行项。`Choice` 任选商品用 `--choice-race <raceId>` 指定选项，兑换请求带 `ch=<选项下标>`。商品 `154`（combo84，激活 1 条星迹线）按客户端 `PetAstrolabe.onLightTrace` 语义只适用于非专属星迹链中内圈与外圈均未点亮的目标，请求需带星迹链索引 `i`；同目标连续兑换多条可用 `--star-trace-count N`，会按未点亮普通星迹链顺序逐个生成请求；回包 `$` 扩展号按客户端 `handleExtErrCode` 口径解析：`3-` 类段（如 `3--117`）为非致命提示，只读回包不因它报异常（其余 `r` 与业务字段照常校验）；写回包仅 `3-` 类且 `r=1` 视为成功，`1-`/`2-` 类、非字符串 `$` 或 `r≠1` 仍按异常/不确定写处理。`directNew` 计划下兑换与 `1022_1` 固定 `pi=-1/ch=0/predRace=0`，兑换写前先校验并构造进化负载；若兑换已扣币但进化未完成，结果输出 `partialState` 结构化恢复信息（禁止重复兑换，按恢复脚本补齐）。永恒战场商店走 `scripts/aoqi-eternalbattlefield-shop.py`：`si1.pr` 为大关通过数（`EBFLevel$4/5` 解锁门槛），`si1.ulw` 为累计登录天数（`PeriodLogin$2`），商品价格用 `4:3237` 永恒战勋（神裁徽记计价商品当前包装不执行）；汇报当前可兑换内容只能取摘要/快照的 `available`（已解锁、未禁换、有剩余限购、余额可支付、Choice 仍有未拥有且未禁换选项，并带 `maxAffordableQty`/`maxAffordableCost`），不得把锁定、售罄、禁换、候选全已拥有或非战勋计价商品列进可兑换清单，历史已兑换只用于扣费记账；`CommonEnhancePrize` 组合 `11-91-31-62-41` 为神运极品，组合 `84` 按未点亮普通星迹链逐条生成请求（负载带 `i=chainIndex`），同一目标一次购买多条用 `--pick 7:pet=<raceId>:qty=4`。账号脚本的具体命令、参数与写操作约束统一查 [脚本与目录索引](scripts-index.md)。

- **禁止长时间静默**：回执中相邻关键进展时间间隔超过 300 秒即被 `aoqi-compliance-guard.py stop-check` 判违规；单次执行可能超过 300 秒前必须先向用户输出可见进展。
