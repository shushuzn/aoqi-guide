# 项目管理与协作规范

本项目是《奥奇传说》页游非官方开源整理，目标是让攻略、图鉴与本地辅助工具**可追溯、可验证、可复现**，同时把账号数据严格隔离在公开仓库之外。

## 工作原则

- **先读后改**：修改前先读 `README.md`、`skills/aoqi-guide/SKILL.md`、对应的 `skills/aoqi-guide/references/` 文档与对应脚本/测试，沿用现有目录和接口，不另起临时脚本替代已有能力。
- **检索先限域**：查规则/代码只扫 `skills/aoqi-guide/`、`scripts/`、`tests/` 中的目标文件，禁止全量 grep `docs/data/` 的大 JSON 生成数据。
- **默认只读**：账号相关脚本默认只读预览；任何写入都必须有用户明确指令或已批准任务契约，写入后回读校验。
- **失败即停**：一次无响应、异常页面、掉线、停服或非预期回包先停下确认，不盲目重试、不探索式点击入口。
- **改动落库**：可复用的修复要落到仓库代码、测试、文档或数据中，不在会话里留一次性脚本；任何 diff 通过 `make check` 后提交并推送 `origin/main`。
- **公开仓库不夹带私密与结论**：账号凭据、实际面板、背包/培养快照、运行结果、具体配阵/通关解法/求解结论都不入库。

## 文档分层

- `skills/aoqi-guide/SKILL.md` 只保留入口、硬约束、参考文档链接与推送流程，不再堆放长命令说明。
- `README.md` 只提供场景入口并链接 `references/scripts-index.md`，不重复维护逐脚本长描述；脚本协议、参数、约束与测试对应关系只在脚本索引维护。
- `skills/aoqi-guide/references/` 按主题维护细节：账号操作、培养与扫描、模拟器与挑战、脚本与目录索引；脚本索引顶部维护「问题关键词 → 脚本 → 测试」快速定位表，并登记每个脚本对应的测试或手工/校验入口。
- 修改脚本或新增脚本时同步维护 `references/scripts-index.md`；新增或拆分测试时同步维护 `tests/README.md`；新增参考文档必须在 `SKILL.md` 登记，由 `check_repo_hygiene.py` 校验脚本/测试索引、引用与必需文件，`check_data.py` 联合校验全部分层文档的硬约束条款。

## 目录职责

| 路径 | 职责 |
| --- | --- |
| `docs/` | 静态攻略站与公开图鉴数据；由归档脚本生成的数据不手改 |
| `guides/` | Markdown 攻略正文 |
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
- `scripts/check_repo_hygiene.py`（敏感文件、冲突标记、文档索引、CI 与忽略规则）
- `tests/` 全量离线回归测试（不连接游戏、不读账号凭据）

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
