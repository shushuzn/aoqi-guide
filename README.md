# 奥奇传说页游攻略与工具（aoqi-guide）

《奥奇传说》页游非官方开源项目：整理攻略、提供可搜索的静态攻略站与官网精灵图鉴存档，并提供本地账号辅助工具、离线战斗模拟、布阵求解与挑战前确认门禁。

- **在线攻略站**：<https://shushuzn.github.io/aoqi-guide/>
- **精灵图鉴**：<https://shushuzn.github.io/aoqi-guide/spirits.html>
- **截图识精灵**：<https://shushuzn.github.io/aoqi-guide/scan.html>
- **我的精灵**：<https://shushuzn.github.io/aoqi-guide/owned.html>
- **模拟器详细说明**：[sim/README.md](sim/README.md)
- **工程与操作约束**：[skills/aoqi-guide/SKILL.md](skills/aoqi-guide/SKILL.md)（细节拆分在 `skills/aoqi-guide/references/`）
- **资料来源**：[sources.md](sources.md)
- **项目管理、文档规范与协作约束**：[PROJECT_MANAGEMENT.md](PROJECT_MANAGEMENT.md)
- **变更记录**：[CHANGELOG.md](CHANGELOG.md)
- **资料更新**：2026-12-27

> 本项目只收录《奥奇传说》页游内容，不采用手游来源与手游术语。页游按周更新，具体数值、机制与活动请以游戏内及官方公告为准。

## 功能总览

### 攻略与图鉴站

`docs/` 是纯静态 GitHub Pages 站点，无外部依赖。

| 页面 | 说明 |
| --- | --- |
| [攻略首页](docs/index.html) | 攻略卡片按板块分 tab，支持搜索、克制速查、来源展开、明暗主题与一键复制提问话术 |
| [精灵图鉴](docs/spirits.html) | 官网精灵图鉴本地存档，支持按时代、属性、职业、名称筛选与排序，展示技能、强化推荐、极限属性、成长故事与官方头图 |
| [截图识精灵](docs/scan.html) | 上传游戏内布阵或仓库截图，点击或框选精灵头像匹配候选精灵与相似度 |
| [我的精灵](docs/owned.html) | 导入官方 H5 扫描结果，在图鉴中标记与筛选「已拥有」，并导出模拟器候选池 |

Markdown 版攻略位于 `guides/`：

| 板块 | 文档 |
| --- | --- |
| 新手开荒 | [guides/beginner.md](guides/beginner.md) |
| 精灵图鉴与培养 | [guides/spirits.md](guides/spirits.md) |
| PVE 关卡机制与流程 | [guides/pve.md](guides/pve.md) |
| 竞技场与 PVP | [guides/pvp.md](guides/pvp.md) |

### 账号辅助工具链

账号脚本默认运行在本地，优先复用已登录的 H5 浏览器会话，账号凭据、实际面板、背包与培养快照都只保存在仓库外或已忽略的本地路径。

| 场景 | 入口 |
| --- | --- |
| 登录扫描、缓存刷新与接口调用 | 见[脚本与目录索引](skills/aoqi-guide/references/scripts-index.md) |
| 可视化操作与任务契约门禁 | 见[脚本与目录索引](skills/aoqi-guide/references/scripts-index.md) |
| 培养状态扫描、单只培养与帕累托自动培养 | 见[脚本与目录索引](skills/aoqi-guide/references/scripts-index.md) |
| 源兽/星神专项选择与库存查询 | 见[脚本与目录索引](skills/aoqi-guide/references/scripts-index.md) |
| 活动领取、回归兑换、月福利与逐梦之途 | 见[脚本与目录索引](skills/aoqi-guide/references/scripts-index.md) |
| 挑战闭环、候选核验与模拟画像导出 | 见[脚本与目录索引](skills/aoqi-guide/references/scripts-index.md) |
| 图鉴归档、进化配置与数据校验入口 | 见[脚本与目录索引](skills/aoqi-guide/references/scripts-index.md) |

账号操作遵循「先预览、再确认、后写入」：默认只读，任何写接口都必须有用户明确指令或已批准任务契约；遇到顶号、掉线或异常页面立即停止；活动入口只走用户点名的具体入口，不探索式点击。逐脚本的协议、参数、写操作约束和对应测试统一维护在[脚本与目录索引](skills/aoqi-guide/references/
  scripts-index.md)，`README.md` 不再重复维护长表。

### 离线战斗模拟与布阵求解

`sim/` 提供纯 Python、无第三方依赖的战斗模拟与搜索工具，详细口径见 [sim/README.md](sim/README.md)。

- **逐只精灵模型**：`sim/models/<sid>.json` 一只精灵一个文件，保留整段技能原文与人工翻译的可执行规则，不使用自动翻译或片段正则抽取。
- **固定种子战斗引擎**：`sim/engine.py` 处理伤害、克制、护盾、通灵、状态、触发与概率掷骰；暴击/防暴、闪避/命中、格挡/破击等概率属性按 `--battle-seed` 固定种子结算，同种子同输入可复现。
- **实际面板唯一来源**：`panels.json` 中的实际六维已聚合等级、天赋、星神、星轮、源兽、元魂、专精与装备的属性，模拟器不重复叠加；面板外只接入有明确来源的开局气势、概率属性、元魂增减伤等效果。
- **敌方配置口径**：敌方只采用关卡 `enemy_panel` 与战斗日志推断出的有效属性（`enemy_inference`），不按官方推荐/满配假设生成星神、星轨、元魂配置；日志可反推的生命、攻防写入面板并附样本数/方法，未观测字段保留模型基础值并在 `enemy_build` 审计中列出 `unmodeled` 缺口。
- **布阵求解器**：`sim/solve.py` 在外部候选池中搜索站位与出场组合；可传入实际面板、星神、星轨、元魂、非面板效果与初始 flag，输出完整养成配置与输入文件哈希。
- **星神配置搜索**：`--stargod-search`（默认关闭）在固定布阵上搜索非万变星神槽位重分配，校验副本不重复、万变槽固定、同精灵普通槽不重复同类星神；只模拟面板外效果，六维属性率随拆卸变化、职业限制与专用背包限制在 `unmodeled` 中列明。`--stargod-fixed` 保持原固定配置。
- **本地确认门禁**：`sim/confirm.py` 汇总多关模拟并核对累计存活与面板覆盖；`--stargod-plan-file` 可直接读取求解器输出的星神方案重算确认，校验槽位覆盖与方案合法性，输出 `stargod_plan` 审计与最终 `star_gods`。退出码 `0` 为确认通过，`3` 为面板未齐全的临时通过，
  `2` 为未通过，`1` 为输入或校验错误。

求解与模拟结论只在本机输出，不写入仓库，也不代表真实账号已经完成挑战；是否进入游戏执行必须另行确认。

## 快速开始

### 本地预览攻略站

```sh
python3 -m http.server 8080 --directory docs
# 打开 http://localhost:8080/
```

### 安装依赖与校验

```sh
pip install -r requirements-dev.txt
make check     # Ruff、字节码编译、JS 语法、数据校验与全部离线测试
make test      # 仅运行离线测试
make lint      # 仅运行 Ruff
make js-check  # 仅检查 docs/*.js 语法
make hygiene   # 仅运行仓库卫生与项目管理门禁
make docs-report  # 查看文档体积、长行与表格单元格体检明细
make serve     # 本地预览 docs/
```

浏览器、H5 扫描与归档脚本依赖按需安装：

```sh
pip install -r requirements-browser.txt
pip install -r requirements-archive.txt
```

其中 `scripts/check_data.py` 与 `scripts/export_modeled.py --check` 负责公开数据一致性，`scripts/check_repo_hygiene.py` 负责阻止账号凭据/运行结果入库，并检查文档索引、Markdown 相对链接、文档体积、CI 与忽略规则；
  `make docs-report` 输出文档体检明细。

### 模拟器最小用法

```sh
python3 sim/solve.py --help
python3 sim/confirm.py --help

# 单关搜索：候选池与完整养成文件都放仓库外
python3 sim/solve.py --stage wanhua1 --own-file aoqi-own-pool.json \
    --panel-file ../aoqi-sim-profile/panels.json \
    --stargod-file ../aoqi-sim-profile/stargods.json \
    --astrolabe-file ../aoqi-sim-profile/astrolabe.json \
    --yuanhun-file ../aoqi-sim-profile/yuanhun.json \
    --effects-file ../aoqi-sim-profile/effects.json \
    --out /tmp/wanhua1-solve.json

# 多关确认（lineups.json 形如 {"wanhua1": [[cell, sid], ...]}；若求解输出含星神搜索方案可加 --stargod-plan-file）
python3 sim/confirm.py --own-file aoqi-own-pool.json \
    --panel-file ../aoqi-sim-profile/panels.json \
    --stargod-file ../aoqi-sim-profile/stargods.json \
    --stargod-plan-file /tmp/wanhua1-solve.json \
    --lineup-file /tmp/lineups.json \
    --out /tmp/confirm.json
```

账号脚本的完整参数、接口约定与操作流程见 [skills/aoqi-guide/SKILL.md](skills/aoqi-guide/SKILL.md)，模拟器模型 schema 见 [sim/schema.md](sim/schema.md)，关卡与模型边界见 [sim/README.md](sim/README.md)。

## 目录结构

```text
.
├── README.md
├── PROJECT_MANAGEMENT.md    # 项目管理、变更流程与账号门禁规范
├── CHANGELOG.md             # 重要变更里程碑
├── Makefile                 # 校验、测试与本地预览入口
├── pyproject.toml           # Ruff 配置
├── requirements-*.txt       # 开发、归档、浏览器依赖
├── sources.md               # 来源与参考清单
├── guides/                  # Markdown 攻略：新手、精灵、PVE、PVP
├── docs/                    # GitHub Pages 静态站与图鉴/识图/我的精灵页面
│   └── data/                # 图鉴索引、分桶存档、头图、头像指纹与接口目录
├── scripts/                 # 归档、账号扫描、接口调用、培养、活动、挑战与模拟画像脚本
├── sim/                     # 战斗引擎、逐只精灵模型、关卡、求解器与确认门禁
│   ├── engine.py
│   ├── stargod.py
│   ├── enemy_build.py
│   ├── solve.py
│   ├── confirm.py
│   ├── README.md
│   ├── models/
│   ├── stages/
│   └── data/
├── tests/                   # 与 scripts / sim 分离的离线回归测试
├── .github/                 # CI 与 Issue/PR 模板
└── skills/aoqi-guide/       # 项目操作规范与约束
```

## 数据与安全边界

- 仓库不保存账号凭据、cookie、实际面板、背包、星神/源兽状态、培养快照或挑战结果；这些内容只写入仓库外或 `.gitignore` 已忽略路径。
- 任何账号写操作（培养、穿戴、领取、转移、挑战等）都必须先只读预览并取得用户明确确认；自动流程也必须遵守任务契约与材料/条件门禁。
- 不把具体攻略、最优阵、通关解法、求解结论或模型进度/数量统计提交到公开仓库。
- 选择与培养候选默认按官方进化链只保留每条链的已拥有最终形态：账号已拥有后代时排除进化前位，不同并行分支都保留，没有灵初版本的精灵保留其神运形态；同 raceId 重复实例默认只留养成度最高的一只。
- 检测到顶号、掉线、停服、异常页面或未授权入口时立即停止，不反复重登或探索式点击。
- 提交任何仓库改动前先运行 `make check`；有改动需要同步提交并推送到 `origin/main`。

## 图鉴归档与更新

图鉴数据由归档脚本生成，不要手动修改 `docs/data/spirits*`：

```sh
python3 scripts/archive_spirits.py            # 增量刷新图鉴列表与新增条目
python3 scripts/archive_spirits.py --refetch  # 全量重抓
python3 scripts/archive_spirits.py --offline  # 使用本地缓存重建
python3 scripts/archive_avatars.py            # 更新头像指纹库
python3 scripts/fetch_h5_pet.py --offline     # 使用 H5 字典缓存重建获取方式与进化链
```

脚本缓存位于 `.spirits-cache/` 与 `.avatars-cache/`，已忽略不入库。H5 登录与账号扫描相关文件同样只保存在本地。

## 来源与免责声明

- 攻略与图鉴内容整理自百田奥奇传说官网公告、官网精灵大全与数值接口、4399 奥奇传说页游站、萌娘百科及玩家社区资料，详见 [sources.md](sources.md)。
- 本项目为非官方开源整理，与百田 / 《奥奇传说》官方无关；内容可能随版本更新过时或有误，欢迎通过 Issue 指出。
