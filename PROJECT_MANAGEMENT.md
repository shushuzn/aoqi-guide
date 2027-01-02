# 项目管理与协作规范

本项目是《奥奇传说》页游非官方开源整理，目标是让攻略、图鉴与本地辅助工具**可追溯、可验证、可复现**，同时把账号数据严格隔离在公开仓库之外。

## 工作原则

- **先读后改**：修改前先读 `README.md`、`skills/aoqi-guide/SKILL.md`、对应的 `skills/aoqi-guide/references/` 文档与对应脚本/测试，沿用现有目录和接口，不另起临时脚本替代已有能力。
- **检索先限域**：查规则/代码只扫 `skills/aoqi-guide/`、`scripts/`、`tests/` 中的目标文件，禁止全量 grep `docs/data/` 的大 JSON 生成数据。
- **默认只读**：账号相关脚本默认只读预览；任何写入都必须有用户明确指令或已批准任务契约，写入后回读校验。
- **失败即停**：一次无响应、异常页面、掉线、停服或非预期回包先停下确认，不盲目重试、不探索式点击入口。
- **改动落库**：可复用的修复要落到仓库代码、测试、文档或数据中，不在会话里留一次性脚本；任何 diff 通过 `make check` 后提交并推送 `origin/main`。
- **公开仓库不夹带私密与结论**：账号凭据、实际面板、背包/培养快照、运行结果、具体配阵/通关解法/求解结论都不入库。

## 文档分层与写作规范

| 文档 | 唯一职责 |
| --- | --- |
| `README.md` | 项目定位、快速开始、文档导航与场景入口；不写进度、模型数量、长规则或攻略细节 |
| `guides/*.md` | 面向玩家的攻略正文；不写工程实现和脚本参数 |
| `skills/aoqi-guide/SKILL.md` | Agent 授权范围、硬约束、参考文档路由与推送流程；不写完整命令和实现细节 |
| `skills/aoqi-guide/references/*.md` | 按主题维护规则与操作事实，是各自主题的唯一事实来源；不复制其他 reference 的整段说明 |
| `skills/aoqi-guide/references/scripts-index.md` | 轻量脚本 → 测试/入口索引与用途速查；完整参数查脚本 `--help` 或所属主题 reference |
| `sim/README.md` | 目录、运行参考、战报回放门禁与模型边界；挑战命令与 `simulation-and-challenge.md` 互链 |
| `sim/stages.md` | 关卡 JSON 字段、万化唯心规则、求解与确认入口；与 `sim/README.md` 互链 |
| `sim/schema.md` | 精灵模型 JSON 顶层字段、`normal`/`super`、引擎原生状态与通灵师 schema；枚举拆到 `sim/schema-enums.md` |
| `sim/schema-enums.md` | 模型 `on` 触发时机、`cond` 条件、`op` 效果与 `who` 目标选择枚举，与 `sim/schema.md` 互链 |
| `sim/extending.md` | 扩展引擎或求解器的流程、求解输出口径、星神/星轨搜索与多 seed 复评 |
| `CHANGELOG.md` | 版本变化与里程碑；不写长流水账和过程自述 |
| `PROJECT_MANAGEMENT.md` | 项目管理、文档规范与协作流程；不写操作手册 |
| `tests/README.md` | 测试分层、运行方式与测试主题索引 |
| `sources.md` | 外部来源与归档位置 |

### 写作规则

- **单一事实来源**：一个事实只在一个文件维护；其他文档用相对链接引用，不复制正文。
- **按职责落笔**：新增内容先选择唯一归属文件；新增参考文档必须在 `SKILL.md` 登记，并同步必要的索引与链接。
- **命令与状态**：命令只保留标准入口与必要门禁，完整参数查脚本 `--help` 或所属 reference；当前状态写 `PROJECT_MANAGEMENT.md`，历史变化写 `CHANGELOG.md`，不在 README、SKILL 或 reference 重复。
- **可读性**：普通段落每行不超过 180 字符，表格单元格避免超过 300 字符；过长内容拆成下方小节或归口到职责文件，不靠极端缩进或单行堆叠。
- **事实性**：只写可验证事实，禁止“按当前游戏技能描述更新”“按当前技能描述更新”“本次优化了相关逻辑”这类套话；公开文档不写账号数据、凭据、数量统计或具体通关解法。
- **链接有效**：Markdown 相对链接必须指向仓库内存在的文件或目录；禁止指向仓库外本地路径。

### 新增参考文档模板

```markdown
# 主题名称

返回主文档：[SKILL.md](../SKILL.md)

## 目标与事实范围
说明本文覆盖的规则、数据或操作边界。

## 规则与操作
按可执行步骤、参数约束和门禁记录事实。

## 验证与相关文件
列出对应脚本、测试、校验命令和其他 reference 链接。
```

新增后执行 `make check`，并把主题登记到 `SKILL.md` 与需要同步的索引。

### 文档体检

- 运行 `make docs-report` 查看超过 20KB 的文档、超过 180 字符的长行、跨文档重复长句以及超长表格单元格明细。
- `make check` 中的 `scripts/check_repo_hygiene.py` 校验 Markdown 相对链接、跨行/未闭合链接与标题锚点、参考文档模板、文档体积、脚本/测试索引
  （文档体检同时扫描未跟踪但未忽略的文件）；普通文档超过 50KB 或 `SKILL.md` 超过 15KB 阻断，超过 20KB、180 字符或重复长句给出体检提醒。
- `scripts/check_data.py` 校验全部 Markdown 文档、模型 notes 与关卡说明中的过程套话。
- 每个版本或每次文档改版运行一次 `make docs-report`；体积和长行提醒属于待整理项，新增文档不得继续增加超限项。

## 目录职责

| 路径 | 职责 |
| --- | --- |
| `docs/` | 静态攻略站与公开图鉴数据；由归档脚本生成的数据不手改 |
| `guides/` | Markdown 攻略正文 |
| `aoqi/` | 跨脚本公共包：路径与 CDP 配置、JSON 原子读写、公共写工具、本地确认硬门禁、账号级禁换策略、精灵图鉴索引、培养策略、挑战策略、宠物获取工具与商店共享支持（`shop_support.py`：价格/选项解析、严格计数、自选宠物串接与操作门禁）；`aoqi/domain/` 放无 I/O 的纯业务规则 |
| `scripts/` | 账号扫描、接口包装、活动/领取/培养/整理、归档与仓库校验脚本 |
| `tests/` | 与实现脚本分离的离线回归测试；主题索引与运行说明见 `tests/README.md` |
| `sim/` | 战斗引擎、逐只精灵模型、关卡、求解器与确认门禁 |
| `skills/aoqi-guide/` | 账号与工程操作硬约束、脚本目录和命令示例；按主题拆分的细节在 `references/` 下 |
| `.github/` | CI 与 Issue/PR 模板 |

## 变更流程

1. **明确目标**：把用户点名要做的操作或项目改进写成任务契约（账号写操作使用 `scripts/aoqi-op-guard.py` 的 `evolve / challenge / nurture / claim / select` 类型，契约保存在仓库外）。
2. **只读核验**：先预览当前状态，确认前置条件、资源、平台限制和影响范围；推荐/自选方案先向用户展示依据。
3. **最小实现**：改代码时同步补离线回归测试；改数据时优先改生成流程或归档脚本；改硬约束时同步更新 `skills/aoqi-guide/SKILL.md`。
4. **质量门禁**：运行 `make check`（Ruff、字节码编译、JS 语法、数据校验、仓库卫生、全部离线测试）。
5. **执行与回读**：用户确认后才执行账号写入；结果写仓库外，写后重新读取账号状态验证，并在回复中汇报消耗与变化。
6. **提交推送**：提交信息使用 `feat(scope): ...`、`fix(scope): ...`、`docs(scope): ...`、`test(scope): ...` 等短说明；推送 `origin/main`；重大变化同步更新 `CHANGELOG.md`。

## 账号写操作门禁

- 任何账号 GUI / computer use 操作前：先写任务契约 → `scripts/aoqi-op-guard.py check` → 每个新页面或最终写操作前 `step`。
- 任选/自选奖励统一走 `kind: select`：先核验账号实际养成状态，再 `propose` 记录带 `slot / choice / basis` 的方案，用户确认原话后 `approve`，最终 surface 必须包含具体选项名。
- 领取/进化/兑换精灵前必须刷新拥有精灵缓存（如 `scripts/aoqi-preclaim-refresh.py` 或写脚本内置刷新门禁）；缓存缺失或刷新失败不得继续。
- 账号操作只走用户点名的入口；出现顶号、掉线、停服提示立即停止，不自动重登抢号。
- 所有写入逐笔发送、失败即停、不自动重试；回读商店/背包/仓库确认结果。

## 数据与隐私边界

- 禁止跟踪：`.aoqi-login/`、`.spirits-cache/`、`.avatars-cache/`、`aoqi-owned*.json`、`aoqi-own-*.json`、`aoqi-*-state.json`、`aoqi-*-pareto.json`、根目录 `aoqi-*.json` 运行结果、`aoqi-sim-profile/`。
- 运行结果默认写到仓库上级目录（如 `../aoqi-reback-exchange-apply.json`），不要为了查看结果把文件移进仓库。
- 公开文档不写账号实际面板、资源余额、具体选择结论或模型/图鉴数量统计；确需说明时写规则、口径与命令。
- 凭据与账号数据只在本地保存，`.gitignore` 与 `scripts/check_repo_hygiene.py` 双重防守。

## 质量门禁

`make check` 是提交与 CI 的统一入口，包含：

- `ruff check .`（正确性与导入底线）
- `python -m compileall`（脚本/模拟器/测试字节码）
- `node --check`（静态站 JS 语法）
- `scripts/check_data.py` 与 `scripts/export_modeled.py --check`（公开数据一致性）
- `scripts/check_repo_hygiene.py`（敏感文件、冲突标记、Markdown 链接/锚点、参考文档模板、文档体积上限、脚本/测试索引、CI 与忽略规则）
- `tests/` 全量离线回归测试（不连接游戏、不读账号凭据），含薄包装脚本 CLI 入口静态扫描与 `--help` 冒烟

新增脚本或命令必须：

- 有对应离线测试（或在现有测试中覆盖其纯逻辑/参数校验）；
- 新测试文件统一命名为 `tests/test_*.py`，支持独立运行，并登记到 `Makefile` 的 `test` 目标；共用夹具/假客户端放非 `test_` 前缀的辅助模块；
- 在 `README.md` 或 `skills/aoqi-guide/SKILL.md` 登记用途；
- 默认只读，写入口显式 `--apply` 且输出目标必须在仓库外；
- 不把账号结果或网络回包原文写入仓库。

## Issue 与 Pull Request

- 问题反馈使用 `.github/ISSUE_TEMPLATE/` 模板，至少写清复现步骤、期望结果、实际结果与环境；数据纠错附官方来源链接。
- PR 按 `.github/pull_request_template.md` 自查：`make check`、测试、文档同步、敏感信息、具体解法边界。
- 提交前确认工作区没有意外生成的结果文件；CI 失败先修复再合并/推送。

## 事故与回归处理

发生误操作、错误推荐、入口越界、凭据/账号数据误入仓库等事故时：

1. 立即停止写入，记录发生了什么、影响了哪些状态，不掩盖、不用新操作抵消。
2. 判断是否需要用户介入恢复（账号状态、已消耗资源）。
3. 在仓库层面补**可复现的回归测试 + 脚本门禁/校验 + 操作规范条目**，避免同类问题再次发生。
4. 运行 `make check`，提交并推送；账号相关结果只写仓库外。

## 维护节奏

- 每周或每次改版后：核对 `README.md` 链接、`CHANGELOG.md` 变更记录、CI 状态与测试覆盖缺口。
- 图鉴/活动数据更新时：走归档脚本与数据校验，不手改生成文件。
- 依赖或 CI 镜像变更时：先本地 `make check`，再观察远端 CI 结果。
- 每次账号任务结束：确认工作区干净、结果文件在仓库外、必要的修复已推送。
