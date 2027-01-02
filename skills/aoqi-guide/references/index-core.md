# 脚本与目录索引：公共模块、门禁与归档

返回主文档：[SKILL.md](../SKILL.md)

返回总索引：[脚本与目录索引](scripts-index.md)

## 公共模块、门禁与归档脚本

公共模块、操作/挑战门禁、离线归档与校验入口的用途和测试入口。

| 脚本 | 类型 | 用途 | 对应测试 / 入口 |
| --- | --- | --- | --- |
| `scripts/_bootstrap.py` | 公共引导 | 脚本共享仓库根路径引导：为 `python3 scripts/*.py` 与测试加载器统一把仓库根加入 `sys.path`，各脚本仅静态导入，不再复制启动样板 | `tests/test_architecture_guard.py` |
| `scripts/aoqi-service-content.py` | 账号工具 | 未引用 AQLib 服务统一接入（核心实现位于 `aoqi/tools/service_content.py`，脚本仅静态转发入口；写前任务契约直接复用 `aoqi.core.op_guard`）：按接口目录列出/描述全部服务，并在 `scripts/data/aqlib-service-policies.json` 对全部 99 服务/1909 方法逐方法显式策略（read/write_guarded/blocked），支持 `--policy` 指定策略清单并校验 `policyRules`/`summary` 一致；只读方法可直接调用，写方法须 `--apply --user-said --task --verify-method` 并写前后回读，年费/充值/商城/改名安全写按策略阻断；支持回调式调用，结果仓库外 | `tests/test_aoqi_service_content.py` |
| `scripts/aoqi-service-policy-sync.py` | 账号工具（离线审计） | AQLib 策略同步：对比接口目录报告新增/移除/改分类服务与方法，校验规则与 `summary`；校验 `scripts/data/aqlib-service-policy-review.json`（schema v2）中 17 个高风险服务/278 个写方法逐方法决策、风险类型、理由与必填只读回读方法（每个 writeGuarded 至少 1 个同服务只读方法），并校验与策略一致；`--apply --user-said` 按目录重建并原子写回策略，审计报告与结果仓库外 | `tests/test_aoqi_service_policy_sync.py` |
| `scripts/aoqi-lineup-audit.py` | 公共模块（只读） | 核心迁入 `aoqi/lineup/lineup_audit.py`；外部攻略精灵名单离线核对：按官方图鉴索引/进化配置/拥有快照解析名称、raceId、歧义与拥有状态（`pack_ready`/`warehouse_needs_retrieve`/`not_owned_exact`/`ambiguous_name`/`unverified`）；`target` 仅按官方 `pet-evo-config.json` 的 `requiredRaces` 核对目标前置并与 `lineup` 隔离；结果只写仓库外 | `tests/test_aoqi_lineup_audit.py` |
| `aoqi/pet/pet_status.py` | 公共模块（只读） | 拥有精灵状态口径单一事实源：背包/仓库实例分类（仓库已拥有需取回，不是未拥有或不能用）、按 raceId/官方名查实例与实例摘要 | `tests/test_aoqi_lineup_audit.py` |
| `scripts/aoqi-compliance-guard.py` | 公共模块/CLI | 五条硬约束代码门禁：回合开始规则重读回执与 sha256 校验、`progress` 校验并记录格式合规的可见「关键进展」到回合回执，`stop-check --receipt` 强制回执含关键进展记录且仅允许目标完成或外部阻断终止、非终止状态必须带 next_action/evidence、stage 校准审计拒绝单样本/未采用/无审计/无来源参数、gate 审计强制 `policy=column` 与非空 matchedSeeds；`replay_gate.py` 回放门禁已接入校准审计与策略校验 | `tests/test_aoqi_compliance_guard.py` |
| `scripts/aoqi-gui.py` | 本地可视化服务 | 核心迁入 `aoqi/tools/gui.py`； 本地可视化服务与 H5 固定操作流程支持；凭据默认读仓库上级 `.aoqi-login` 并兼容旧目录；登录复用共享 Chromium/SwiftShader 启动参数与 WebGL 预检 凭据加载复用在 `aoqi.core.credentials`；| `tests/test_aoqi_gui.py` |
| `scripts/aoqi-op-guard.py` | 任务契约门禁 | 账号操作任务契约、状态核验与方案确认门禁（GUI/写操作前必须调用；核心实现位于 `aoqi/core/op_guard.py`，脚本仅 CLI 入口）；自选奖励同一槽位只允许一个具体推荐选项，拦截待定/由用户选择等占位写法；`check-exchange --task --user-said` 强制兑换写前存在已批准 `kind:select` 方案、明确肯定确认原话且与 `proposal.user_confirmation` 完全一致，拒绝“继续”等泛泛/否定回复 | `tests/test_aoqi_op_guard.py` |
| `aoqi/events/local_confirm_gate.py` | 挑战门禁 | **所有关卡挑战写请求统一本地确认硬门禁**：校验 `sim/confirm.py` 输出的 `confirmed=true`/`verdict=confirmed`/`policy=column`/`panels_complete=true`/`models_complete=true`/`rule_gaps=[]`/`model_gaps=[]`/`seed_sweep.incomplete=false`/`sensitivity_safe=true`，并校验目标关卡 `cleared=true` 且 `lineup` 非空（`--stage-id` 指定精确关卡；省略要求至少一个 cleared 关卡）；被 `aoqi-challenge.py`、`aoqi-lingchuwen.py`、`aoqi-lingchuzhengli.py`、`aoqi-seasonpves4.py`、`aoqi-newbietraining.py`/`-loop.py`、`aoqi-arena.py`、`aoqi-eternalbattlefield.py`、`aoqi-longtingxunli.py` 等挑战入口复用，缺失/未确认时连接游戏前 exit 2 零写入 | `tests/test_aoqi_lingchuzhengli.py` |
| `scripts/aoqi-owned-model-gate.py` | 模拟门禁 | **拥有精灵全量建模门禁**：扫描 `aoqi-owned.json` 的全部已拥有实例（背包 pack + 仓库 vip），检查每只都能解析为模型 sid、存在 `sim/models/<sid>.json` 且模型无 `model_assumptions` 占位；缺失/无法解析/占位时输出完整缺口清单并 exit 2；`sim/solve.py` 与 `sim/confirm.py` 启动前自动调用同一门禁，不完整直接阻断本地模拟 | `tests/test_owned_model_gate.py` |
| `aoqi/pet/pet_acquire.py` | 公共模块（只读） | `PetOpen`/`PetGain` 获取路线解析（官方 `evoType`/`cmdEvoId`/`requiredRaces`，目标已拥有阻断，`evoType=3` 有前置固定继承、无前置直接新获得）、`1022_1` 负载不变量校验、前置取回与进化 JS 模板（写前实时复核目标未拥有/前置实例与位置、写后按新增实例差异回读）、购买/领取后执行与写统计合并；供月福利、联盟商店、回归兑换等复用 | `tests/test_aoqi_pet_acquire_utils.py` 
| `scripts/archive_avatars.py` | 离线归档/导出 | 图鉴头像指纹抓取/构建脚本，支持离线缓存重建与原子 JSON 写入 | `tests/test_archive_scripts.py` |
| `scripts/aoqi-spirits-weekly-sync.py` | 离线归档/导出 | **H5 图鉴每周同步**：默认读 `.spirits-cache/pet-dict.json`（`--refresh-h5` 先在线刷新），只把获取方式有效且不在主索引/基线别名内的新增精灵并入主索引与分桶，自动以已有 `h5-extra` 最大 id 推算下界并幂等落盘；`--dry-run` 只报告 | `tests/test_spirits_weekly_sync.py` |
| `scripts/archive_spirits.py` | 离线归档/导出 | 核心迁入 `aoqi/lineup/spirits_archive.py`；图鉴列表/分桶索引存档抓取/构建脚本，支持离线缓存重建与原子 JSON 写入；重建时保留统一主索引中的 `source=h5-extra` 补充条目 | `tests/test_archive_scripts.py`、`tests/test_spirits_weekly_sync.py` |
| `scripts/check_data.py` | 校验门禁 | 校验 JSON、站点引用、图鉴数据、技能契约与全 Markdown 过程套话 | `make data-check` |
| `scripts/check_repo_hygiene.py` | 校验门禁 | 仓库卫生与文档规范门禁：敏感文件、链接/锚点、模板、体积、索引、CI 与忽略规则 | `tests/test_check_repo_hygiene.py` |
| `scripts/run_tests.py` | 校验门禁 | 并行测试 runner：按文件大小调度并汇总耗时与结果，由 `make test` 调用 | `tests/test_check_repo_hygiene.py` |
| `scripts/export_modeled.py` | 离线归档/导出 | 从 `sim/models/` 导出已建模 id 列表到 `docs/data/modeled-sids.json` | `make data-check` |
| `scripts/export_challenge_pool.py` | 离线归档/导出 | 从公开图鉴/关卡/进化配置归档导出挑战候选池到 `docs/data/challenge-pool.json`（schema `/4`），含获取方式分类、本地建模标记、缩略图、前置 raceId、共享 `prereqNodes` 节点字典、多步前置链与截断标记、节点获取状态；导出与 `--check` 前校验 schema、唯一 id、节点引用、状态枚举与截断深度 | `tests/test_challenge_picker.py`、`make data-check` |
| `scripts/fetch_h5_evo_config.py` | 离线归档/导出 | 从官方 H5 配置离线生成 `docs/data/pet-evo-config.json`（evoType 与前置形态） | 手工归档工具（输出由 `check_data.py` 校验） |
| `scripts/fetch_h5_pet.py` | 离线归档/导出 | H5 精灵获取方式与进化链生成脚本，支持离线缓存重建与原子 JSON 写入；自动登录复用共享 `launch_game_page`，AQLib 就绪超时报错并关闭浏览器 凭据与页面启动复用在 `aoqi.core.credentials` / `aoqi.core.api_client`；| `tests/test_fetch_h5_evo_config.py` |
