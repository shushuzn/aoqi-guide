# 奥奇传说页游攻略（aoqi-guide）

《奥奇传说》**页游**（当前版本：灵初时代）攻略速查项目：Markdown 文档 + 一个可搜索、可筛选的静态攻略站 + 官网全量精灵图鉴存档（含官方头图）+ 截图认精灵工具。

- **在线攻略站**：<https://shushuzn.github.io/aoqi-guide/>
- **精灵图鉴全量存档**：<https://shushuzn.github.io/aoqi-guide/spirits.html>
- **截图识精灵**：<https://shushuzn.github.io/aoqi-guide/scan.html>
- **我的精灵**：<https://shushuzn.github.io/aoqi-guide/owned.html>
- **资料更新至**：2026-12-26（攻略）· 2026-12-26（精灵图鉴存档）

> 只收**页游**内容。整理时已剔除《奥奇传说》手游来源（TapTap 官方论坛、4399 手机站等）与手游术语（神曜、灵纹、源起等）。页游每周五版本更新，之后的数值、Buff 与关卡环境可能变化。

## 内容板块

| 板块 | 文档 | 内容 |
| --- | --- | --- |
| 新手开荒 | [guides/beginner.md](guides/beginner.md) | 起步顺序、新手副本与 21 天福利、资源渠道、每周节奏、开荒星神配置 |
| 精灵图鉴与培养 | [guides/spirits.md](guides/spirits.md) | 神属性克制速查、极限战斗力榜、职业分工、品级、星神槽与星轮突破、通灵师与主 C |
| PVE 关卡打法 | [guides/pve.md](guides/pve.md) | 灵初时代新机制、挑战通用流程、当周挑战实例（灵初暗龙 / 璨金 / 希望 / 亚咪 / 灵初温全民挑战第 1 阵 等）、永恒战场、日常产出 |
| 竞技场 PVP | [guides/pvp.md](guides/pvp.md) | 排位赛换届规则、奖章兑换、2026 冬环境 Buff、破阵思路、平民排位 |
| 精灵图鉴全量存档 | [docs/spirits.html](docs/spirits.html) · [docs/data/spirits-index.json](docs/data/spirits-index.json) | 官网「精灵大全」精灵逐只抓取：技能表、成长故事、强化推荐、职业 / 属性 / 极限战力 / 极限属性 + 官方头图 |
| 截图识精灵 | [docs/scan.html](docs/scan.html) · [docs/data/spirits-avatars.json](docs/data/spirits-avatars.json) | 上传游戏布阵 / 仓库截图，点一下或框住方形精灵头像即可认出是哪只精灵（头像指纹库） |
| 我的精灵 | [docs/owned.html](docs/owned.html) | 登录官方 H5 游戏后一键扫描账号拥有的精灵（精灵背包 + 精灵仓库），导入后图鉴标注 / 筛选「已拥有」，并可导出布阵求解器候选池 |
| 布阵求解器 | [sim/README.md](sim/README.md) | 每只精灵一份模型 `sim/models/<sid>.json`（整段技能原文 + 逐只手工翻译的可执行模型）→ 固定种子概率战斗引擎（`sim/engine.py`）→ 爬山求解（`sim/solve.py`，候选池由 `--own/--own-file` 或关卡文件传入） |

另附：[来源与参考](sources.md)（攻略来源、图鉴存档 / 识图来源、伤害公式来源，逐条标注日期、链接与用途）。

## 在线攻略站

`docs/` 是 GitHub Pages 站点（纯静态 HTML / CSS / JS，无外部依赖）：

- 攻略卡片按板块分 tab，支持关键词搜索（标题命中会自动展开）
- 常显面板：神属性克制速查、官网极限战斗力榜头部
- 每条攻略可展开看要点、来源日期与原链接
- 「复制提问」/「复制配阵提问」：一键复制提问话术，粘贴到豆包等 AI 助手继续问
- 明暗主题切换（默认跟随系统）
- **精灵图鉴页**（`docs/spirits.html`）：官网精灵大全全量存档，按时代（灵初 / 神运 / 星迹 / 炫彩 / 历代）、属性、职业筛选，支持精灵名 / 属性 / 职业 / 日期搜索与排序；点开任意一只可看技能表、强化推荐、成长故事、极限属性、官方图鉴页链接；支持 `#id=322526` 深链直达；卡片与详情弹窗都带官方头图（本地 WebP，加载失败回退官网图床）
- **截图识精灵页**（`docs/scan.html`）：上传游戏内布阵 / 仓库截图，点一下头像或拖一个方框框住方形头像，即列出候选精灵与相似度；点候选直达图鉴详情；支持选择文件、拖拽、粘贴截图
- **我的精灵页**（`docs/owned.html`）：打开官方 H5 游戏登录并进入主界面后，运行本页提供的书签小工具（或控制台代码）扫描账号的精灵背包与精灵仓库，下载 `aoqi-owned.json` 后回到本页导入（只存本机 localStorage）；图鉴页随即可标注「已拥有」、按「只看已拥有」筛选，并可导出 `sim/solve.py --own-file` 用的候选池

本地预览：

```sh
python3 -m http.server 8080 --directory docs
# 打开 http://localhost:8080/
```

## 目录结构

```text
.
├── README.md
├── Makefile                 # 本地统一校验 / 预览入口
├── pyproject.toml           # Ruff 等工程工具配置
├── requirements-dev.txt     # 开发工具依赖
├── requirements-archive.txt # 图鉴归档脚本依赖
├── requirements-browser.txt # 可视化 / H5 扫描脚本依赖
├── sources.md               # 来源与参考清单
├── skills/aoqi-guide/       # 项目 Skill：工程约束、建模、本地确认门禁与推送流程
├── guides/                  # Markdown 版攻略（按板块分篇）
│   ├── beginner.md
│   ├── spirits.md
│   ├── pve.md
│   └── pvp.md
├── scripts/
│   ├── archive_spirits.py   # 精灵图鉴全量抓取 / 解析 / 构建脚本（含头图 WebP 转存，可重跑）
│   ├── archive_avatars.py   # 用 BWiki 半身像生成「截图识精灵」头像指纹库（可重跑）
│   ├── check_data.py        # 校验仓库 JSON 数据可解析
│   ├── export_modeled.py    # 从 sim/models 导出已建模精灵 id 列表（「我的精灵」候选池用）
│   ├── aoqi-api.py          # 游戏 H5 接口统一包装：接口目录、实时调用、事件 / 回调
│   ├── aoqi-scan.py         # 保存账号凭据并自动扫描已拥有精灵与昵称卡（本地可选，凭据不入库）
│   ├── aoqi-source-scan.py  # 只读采集灵初 / 神运两个时代的源兽神觉状态（默认跳过旧时代仓库精灵）
│   ├── aoqi-source-pareto.py # 基于账号实际源兽状态计算神源兽任选帕累托前沿与推荐
│   ├── aoqi-cultivation-scan.py # 一次只读接口调用采集灵初 / 神运的完整培养状态（各培养子系统）
│   ├── aoqi-cultivate-pareto.py # 基于账号实际培养状态计算精灵培养帕累托前沿与下一步只读预览命令
│   ├── aoqi-cultivate-pareto-auto.py # 按帕累托前沿自动逐项培养精灵，材料不足或培养完毕即停（默认只读）
│   ├── aoqi-cultivate.py    # 用接口培养单只精灵（经验池升级 / 金币天赋培养 / 星神槽升级 / 星神穿戴 / 星轮点亮 / 星轮闪耀 / 星轮突破 / 源兽神觉 / 元魂 / 专精 / 装备）：默认只读预览，显式 --apply 写入并回读校验
│   ├── aoqi-stargod-scan.py # 只读采集灵初 / 神运两个时代的星神槽位、官方推荐红星与库存
│   ├── aoqi-sim-profile.py  # 从培养/星神快照导出模拟器输入（实际面板 + 星神 + 星轨 + 元魂等阶 + 非面板效果，仓库外）
│   ├── aoqi-stargod-pareto.py # 基于账号实际星神状态计算红色星神任选帕累托前沿与推荐
│   ├── aoqi-pet-organize.py # 按时代整理精灵背包与仓库：默认只读预览，显式 --apply 执行接口转移
│   ├── aoqi-challenge.py    # 自动挑战最小闭环：只读预览挑战请求，用户确认后按计划指纹单次发送（不循环、不自动重试）
│   ├── aoqi-gui.py          # 本地可视化操作服务：常驻 Chromium + 画面文本断言 + 掉线锁定（凭据不入库）
│   └── aoqi-op-guard.py     # 账号操作任务契约、养成状态核验与方案确认门禁：先核验后确认，禁止探索式点击
├── tests/                   # 与 scripts / sim 分离的离线回归测试
│   ├── test_aoqi_gui.py     # 可视化服务动作与文本定位回归测试
│   ├── test_aoqi_op_guard.py # 账号操作任务契约与入口门禁回归测试
│   ├── test_aoqi_scan.py    # 账号扫描 / 候选池 / 实际面板回归测试
│   ├── test_aoqi_api.py     # 游戏接口目录与请求构造回归测试
│   ├── test_aoqi_source_scan.py    # 源兽状态扫描的时代过滤与字段配置回归测试
│   ├── test_aoqi_source_pareto.py  # 源兽升阶规则与帕累托选择回归测试
│   ├── test_aoqi_cultivation_scan.py # 培养状态统一查询与字段汇总回归测试
│   ├── test_aoqi_cultivate_pareto.py # 培养帕累托前沿与下一步预览回归测试
│   ├── test_aoqi_cultivate_pareto_auto.py # 帕累托自动培养循环与动作上限回归测试
│   ├── test_aoqi_stargod_scan.py   # 星神状态扫描与官方推荐红星读取回归测试
│   ├── test_aoqi_stargod_pareto.py # 星神装备槽位规则与帕累托选择回归测试
│   ├── test_aoqi_pet_organize.py   # 背包与仓库按时代整理的开关与汇总回归测试
│   ├── test_aoqi_cultivate.py      # 单只精灵接口培养的目标等级、预览阻断与写入回读回归测试
│   ├── test_aoqi_challenge.py      # 自动挑战计划校验、预览与单次发送门禁回归测试
│   └── test_sim.py          # 模拟器与求解器回归测试
├── sim/                     # 布阵求解器：技能原文 → 可执行规则 → 战斗模拟 → 搜索摆法
│   ├── engine.py            # 固定种子概率战斗引擎（伤害/克制/灵盾/通灵/状态/触发/概率掷骰）
│   ├── models/<sid>.json    # 每只精灵一份模型：整段技能原文 + 可执行模型
│   ├── stages/wen1.json     # 关卡：敌阵站位、己阵候选池、幻元属性变体
│   └── solve.py             # 爬山 + 多起点随机重启求解（--own/--own-file 传候选池）
└── docs/                    # GitHub Pages 静态攻略站
    ├── index.html
    ├── style.css
    ├── app.js
    ├── data.js              # window.AOQI_DATA：攻略结构化数据
    ├── spirits.html         # 精灵图鉴页（全量存档检索）
    ├── spirits.css
    ├── spirits.js
    ├── scan.html            # 截图识精灵页
    ├── scan.css
    ├── scan.js
    ├── owned.html           # 我的精灵页（登录扫描已拥有 → 图鉴标注 / 候选池导出）
    ├── owned.css
    ├── owned.js
    ├── data/
    │   ├── spirits-index.json       # 精灵索引
    │   ├── spirits/
    │   │   ├── 9.json … 129.json    # 按 id // 2500 分桶的完整存档
    │   │   └── api-extra.json       # 官方接口额外记录
    │   ├── thumbs/<bucket>/<id>.webp  # 官方头图（WebP）
    │   ├── spirits-avatars.json     # 截图识精灵头像指纹库
    │   ├── modeled-sids.json        # 已建模精灵 id 列表（「我的精灵」导出候选池用）
    │   └── aqlib-api.json           # 游戏 H5 接口目录：服务 / 方法签名 / 属性 / 事件常量
    ├── icon.svg
    └── .nojekyll
```

站点数据在 `docs/data.js`，文档由同一份数据整理而来；更新攻略时文档与站点一起改。精灵图鉴存档由 `scripts/archive_spirits.py` 生成，不要手改 `docs/data/spirits*`。

## 本地开发与校验

`requirements-dev.txt` 提供 Ruff，`requirements-archive.txt` 提供归档脚本依赖，`requirements-browser.txt` 提供浏览器自动化依赖；`.github/workflows/ci.yml` 会在推送与 PR 时自动执行同一套检查。

```sh
pip install -r requirements-dev.txt
make check     # Ruff + 字节码编译 + JS 语法 + 数据一致性 + 回归测试
make test      # 仅运行回归测试
make lint      # 仅运行 Ruff 检查（正确性 + 导入排序）
make js-check  # 仅检查 docs/*.js 语法（需要 Node.js）
make serve     # 本地预览 docs/（默认 8080）
```

## 精灵图鉴全量存档

官网「精灵大全」里**每一只**精灵都有独立记录（图鉴编号 22707–322526），逐只抓自官网图鉴页 `https://aoqi.100bt.com/jingling/<id>.html`，再用官方数值接口 `http://service.100bt.com/aoqielf/getAll.jsonp` 补齐职业 / 属性 / 极限战力等数值。

每条记录的字段：

| 字段 | 说明 |
| --- | --- |
| `id` / `name` | 图鉴编号与精灵名（含 `[灵初]` 等时代前缀） |
| `era` | 时代：灵初 / 神运 / 星迹 / 炫彩 / 历代 |
| `attr` / `godAttr` / `role` | 属性、神属性、职业（来自官方数值接口） |
| `power` / `release` / `stats` | 极限战力、上线日期、极限属性（生命 / 超物攻 / 超物防 / 超魔攻 / 超魔防 / 速度） |
| `img` / `url` / `template` | 官网图鉴图 URL、官网图鉴页、页面模板（`tujian` 新版 / `article` 旧版） |
| `thumb` | 本地头图相对路径 `thumbs/<bucket>/<id>.webp`（官网精灵大全列表的缩略图，全都有） |
| `skills[]` | 技能表：分类、技能名（含类型）、特效 |
| `rec` | 强化推荐：星神 / 源兽 / 传说石 / 天赋双星 / 阵型配置等 |
| `story` / `boss` / `evo` | 成长故事、BOSS 打法、神属材料（新版模板） |
| `articleTitle` / `articleTime` / `desc` / `article` | 旧版图鉴文章页的标题、时间、简介与正文 |
| `aliases` | 同一 id 的其它可匹配名称：官网列表旧名 + 官方图鉴页标题里的进化链前身名（如 吉尔 → 吉尔斯、小斯巴克 → 斯巴克斯、铁甲龙 → 擎天） |
| `evoPath` | 进化链，按「初始形态 → … → 当前形态」顺序排列；优先取游戏内 `PetDataService.getPetOrderEvoLink` 配置，缺省回退官方图鉴页标题 |
| `evoSource` | 进化链来源：`h5`（游戏内配置）/ `title`（官方图鉴页标题） |
| `obtain` | 获取方式（游戏内精灵图鉴记录 `_birthPlace`，可多条；标注「活动已下线」的为历史途径） |

数据文件：

- `docs/data/spirits-index.json`：索引，`cols` 为 `["id","name","era","attr","godAttr","role","power","release","aliases"]`，`rows` 按 id 降序，页面搜索 / 筛选只读这一份。
- `docs/data/spirits/<bucket>.json`：`bucket = id // 2500` 分桶，每桶 `{"bucket":N,"items":[...]}`；点开详情时按桶按需加载。
- `docs/data/spirits/api-extra.json`：官方数值接口里有、但「精灵大全」列表里没有的记录（多为 1/2/3 阶形态与未建图鉴页的形态）。
- `docs/data/spirits-h5.json`：H5 游戏精灵字典补充数据（schema `aoqi-h5/1`），按精灵 id 存放 `obtain` 获取方式与现代精灵 `evoPath` 进化链，重建分桶时合并进对应记录。
- `docs/data/thumbs/<bucket>/<id>.webp`：官方头图（与分桶同规则 `bucket = id // 2500`），来自官网精灵大全列表的懒加载缩略图地址（`dsrc`，约 140×130 / 104×102 PNG），原样保留透明通道转存 WebP（质量 80）；图鉴卡片 52×48、详情弹窗原尺寸展示。
- `docs/data/spirits-avatars.json`：截图识精灵的头像指纹库（schema `aoqi-spirits-avatars/1`，见下节）。

时代 `era` 判定：名字前缀带 `[灵初]` `[神运]` `[星迹]` `[炫彩]` 的直接取该前缀；否则按上线日期划分（≥ 2025-05-27 灵初，≥ 2023-11-21 神运，≥ 2022-05-31 星迹），其余归「历代」。

图鉴页卡片与详情弹窗的图优先用本地头图（`thumb` 字段）；只有本地头图缺失或加载失败时，详情弹窗才回退官网图床缩略图（`img` + `?imageMogr2/thumbnail/320x300!`），再失败隐藏。

### 更新存档

```sh
pip install -r requirements-archive.txt
python3 scripts/fetch_h5_pet.py --offline     # 用 H5 字典缓存重建 docs/data/spirits-h5.json（无需登录）
python3 scripts/fetch_h5_pet.py               # 用已保存的 H5 账号登录拉取最新字典与进化链缓冲
python3 scripts/archive_spirits.py            # 增量：刷新列表与数值接口，只抓新增精灵页
python3 scripts/archive_spirits.py --refetch  # 全量重抓
python3 scripts/archive_spirits.py --offline  # 不联网，用 .spirits-cache/ 缓存重建 docs/data（自动合并 spirits-h5.json）
```

脚本把列表页、数值接口与原始 HTML 缓存在仓库根目录的 `.spirits-cache/`（已 gitignore），重建时自动写出索引、分桶文件与 `api-extra.json`；`fetch_h5_pet.py` 默认复用 `aoqi-scan.py` 保存的 H5 登录凭据（`--login-dir` 可指定目录），只导出精灵字典里的公开名称 / 获取方式 / 进化链，不写入账号凭据；`--date YYYY-MM-DD` 可指定索引的 `updatedAt`（默认北京时间当天）。头图原图缓存在 `.spirits-cache/thumbs_raw/`，转 WebP 时按 mtime 判断是否需要重转，`--offline` 也会把缓存里的头图转进 `docs/data/thumbs/`。

### 截图识精灵（头像指纹）

游戏内布阵 / 仓库界面的方形精灵头像是独立素材，和官网列表那 140×130 的头图不是同一张图（裁切、配色、画风都有差异，直接比对认不出来）。所以识图库改用 **BWiki（wiki.biligame.com/aoqi）的"精灵半身像"**（游戏内头像就是半身像的方形脸部裁切）生成指纹：

- 匹配方法：把用户框出的方形头像取中心 72%（避开四角属性圆标 / 皮 / 灵 徽标）缩成 8×8 块平均 RGB（192 维）；库中每只精灵预先按多组候选裁剪各生成 192 维向量，比对时取最高相似度（`1 − 平均绝对差 / 255`），按相似度排序取靠前的候选。
- 覆盖：BWiki 有半身像且名字能对上的精灵。没有半身像的老精灵、皮肤、异形头像识别不到。
- 页面给了每只候选的相似度与档位（很像 / 较像 / 不确定），相似度太低会提示重新框；点候选跳 `spirits.html#id=<id>` 看技能与数值。
- 不读文字：游戏字体 OCR 不可靠，匹配纯靠画面。
- 生成 / 更新：`python3 scripts/archive_avatars.py`（BWiki 会对短时间内的批量请求返回 HTTP 567 限流，脚本已做退避重试）；`--refetch` 忽略缓存全量重抓，`--offline` 只用 `.avatars-cache/` 缓存重建 JSON。
- 版权：半身像素材版权归百田 / 《奥奇传说》官方所有，本项目只存 8×8 低维颜色指纹用于识别检索，不存原图。

### 数据说明与已知限制

- 官方图鉴页有部分页面的技能表本身为空（多为皮肤 / 形态页）；有些新上线精灵的技能表还是官网占位文字「敬请期待！」——存档如实保留，页面会标注。
- 2015 年前的老精灵没有官方数值接口记录，只有图鉴页的文章资料（无职业 / 战力字段）。
- 官网列表把 id `53213` 同时挂上了「玄火」和「天羽」（页面实为天羽）：主名取「天羽」，「玄火」存进 `aliases`，搜索「玄火」也能命中。
- 官方图鉴页标题里的进化链前身名（如 吉尔、小幽、小斯巴克、铁甲龙）会一并写入 `aliases`，图鉴搜索和账号扫描都可按前身名匹配到最终形态。**进化路径**优先取游戏内 `PetDataService.getPetOrderEvoLink` 配置（覆盖现代各时代形态，按游戏内链路顺序展示并高亮当前形态），没有配置时回退官方图鉴页标题；皮肤 / 形态页不会硬套本体进化链。**获取方式**取游戏内精灵字典的 `_birthPlace` 记录（精确同名匹配，带「（神光）」等形态后缀时回退本体记录；标注「活动已下线」的照实保留）；两者查不到的精灵不猜测填充。官方精灵图鉴未收录的纪念萌宠（如万圣节学霸鬼 / 学渣鬼 / 倒霉鬼）没有条目可匹配，扫描时仍会如实列为未匹配。
- 官网列表里「风影」（100140）、「水影」（97653）的链接指向的是心得页而不是图鉴页，未纳入图鉴存档。
- **极限战力** 取自官方数值接口的 `sword` 字段；未命中接口的老精灵没有战力数据，页面显示「—」。
- **头图** 是官网精灵大全列表的缩略图（140×130 或 104×102 带透明 PNG 转 WebP），不是高清立绘；高清原图仍走官网图床（`img` 字段）。
- **截图识精灵** 只覆盖有 BWiki 半身像的精灵；只在布阵 / 仓库那种"方形半身头像"上效果最好，活动界面的脸部特写头像（如"奖励多选一"）或裁剪很紧的图准确率会低。识别不读精灵名字文字，也不识别截图里的其他元素。

## 我的精灵（登录扫描已拥有的精灵）

`docs/owned.html` 可以读出账号当前拥有的精灵，用来在图鉴页标注 / 筛选「已拥有」，或导出布阵求解器可用的我方候选池。

为什么不在攻略站里直接登录：`docs/` 是 GitHub Pages 纯静态站，没有后端，浏览器也不允许 `github.io` 跨站读取百田登录态；官方 H5 游戏的精灵数据走登录后的游戏内服务，不是可跨域调用的 HTTP / JSONP 接口。所以扫描只在已登录的官方 H5 游戏页里、你的浏览器本机完成，账号和清单都不上传。

用法：

1. 用电脑浏览器打开 <https://aoqi.100bt.com/h5/>，登录百田账号并进入游戏主界面。
2. 在 `docs/owned.html` 把「扫描拥有的精灵」按钮拖到浏览器书签栏（或复制页上的控制台代码，在游戏页 F12 → Console 粘贴回车），回到游戏页点一下书签。
3. 脚本通过游戏页里的 `AQLib.ServiceContainer` 读取 `PetDataService` 的精灵背包（`getMyPets`，租赁精灵自动排除）与 `PetWarehouseService` 的精灵仓库（`viewAllPetInWarehouse`），下载 `aoqi-owned.json`。
4. 回到 `docs/owned.html` 导入 `aoqi-owned.json`（只保存在本机 `localStorage`）。之后 `spirits.html` 的卡片与详情会标「已拥有」，工具栏可勾选「只看已拥有」；`?owned=1` 可直接打开已拥有筛选。

### 保存账号自动扫描（可选，本地使用）

不想每次都手动拖书签，可以用 `scripts/aoqi-scan.py` 保存账号回调凭据并自动换新会话扫描（依赖 `playwright` 与 Chromium）：

```sh
# 首次：从已扫码登录过的 Chromium History 提取并保存 QQ 登录回调凭据，随后立即扫描
python3 scripts/aoqi-scan.py --bind-history --history /path/to/Chrome/Default/History
# 之后：用保存的凭据换新 h5_auth_sid，无头扫描并更新 aoqi-owned.json / aoqi-own-pool.json / aoqi-own-panels.json
python3 scripts/aoqi-scan.py
# 复用已登录浏览器的调试会话扫描（不重新登录，不关闭浏览器）
python3 scripts/aoqi-scan.py --cdp http://127.0.0.1:9333
```

- 凭证保存在 `.aoqi-login/account.json`（权限 600，含 `secretCode` 等登录凭据，已由 `.gitignore` 忽略），**不要提交到仓库**。
- 扫描同时记录每只精灵的 `panel`（实际六维 `life/pa/pd/ma/md/speed`）：背包精灵直接读 `PetDataService.getMyPets` 的 `battleProperty`；仓库列表只给简略字段，逐只走 `PetDataService.viewSinglePet` 只读详情补齐（服务端会限频，脚本按只节流并分批重试）。养成或换装后可用 `--refresh-panels` 忽略缓存重取。
- `aoqi-own-panels.json` 是 `{sid: {life, pa, pd, ma, md, speed}}` 映射，可直接作为 `sim/solve.py --panel-file` 与 `sim/confirm.py --panel-file` 的输入；`--regen-pool` 会同时按当前图鉴重新匹配候选池与该面板文件。名称匹配到多个形态时用游戏字典属性（`att1Desc` 对比图鉴属性列）消歧。
- 想让模拟器带上完整养成：用 `scripts/aoqi-sim-profile.py --state <培养快照> --stargod-state <星神快照> --raw-pets <原始宠物快照> --out-dir <仓库外目录>` 导出 `panels.json`、`stargods.json`、`astrolabe.json`、`yuanhun.json`、`effects.json` 与 `meta.json`，求解时同时传 `--panel-file`、`--stargod-file`、`--astrolabe-file`、`--yuanhun-file`、`--effects-file`。实际面板是唯一属性来源（等级/天赋/星神/星轮/源兽/元魂/专精/装备的属性已聚合其中，不重复加）；额外只模拟有明确来源的非面板效果：星神开局气势（气吞山河 / 气贯星河）、已激活元魂专属的伤害/减伤，以及星轨选中星迹与元魂等阶带来的暴击/防暴/命中/闪避/破击/格挡（汇总在 `effects.json.chance`，模拟时按 `--battle-seed` 固定种子掷骰，同种子可复现）；求解结果会按布阵输出每只精灵的星神、星轨、元魂等阶配置（`star_gods` / `astrolabe` / `yuanhun`）、`battle_seed` 与输入文件哈希（`profile`）；其余口径见 `sim/README.md`。
- 扫描会同时通过 `NNameCardService` 读取昵称卡图鉴定义与 `myMaterialsMap` 已拥有列表，并把结果写入 `aoqi-owned.json` 的 `nicknameCards` 字段（含卡名、数量、容量等）；终端会打印已拥有昵称卡清单。
- 可用 `--login-dir` / `--out-dir` / `--chromium`（或环境变量 `AOQI_LOGIN_DIR` / `AOQI_OUT_DIR` / `AOQI_CHROMIUM`）覆盖默认路径；默认扫描输出到仓库根目录的 `aoqi-owned.json`、`aoqi-own-pool.json` 与 `aoqi-own-panels.json`（含账号数据，均已在 `.gitignore` 忽略，不入库）。
- 若登录凭据失效，重新扫码登录后执行一次 `--bind-history` 即可更新。

### 精灵培养状态统一查询（本地只读）

需要一次查看账号目标时代精灵的完整培养状态（等级、六维、天赋、星神、星轮、源兽、元魂、专精、装备）时，用 `scripts/aoqi-cultivation-scan.py`：

```sh
python3 scripts/aoqi-cultivation-scan.py --cdp http://127.0.0.1:9333 --eras 灵初,神运 --out ../aoqi-cultivation-state.json
```

- 背包精灵直接由 `PetDataService.getMyPets` 一次返回全部培养字段，不再逐只 `viewSinglePet` 或逐页读界面；仓库只读一次列表，仅当仓库仍有目标时代精灵时才逐只补详情并节流。
- 输出包含各培养子系统结构化字段与覆盖统计，结果只存放在仓库外，不提交账号数据。

### 精灵接口培养（单只 · 默认只读预览）

用户点名要培养某只精灵时，用 `scripts/aoqi-cultivate.py` 先做只读预览，再显式 `--apply` 写入。支持经验池升级、金币天赋培养 / 双星星能分配 / 星能重组、星神槽升级、星轮点亮、源兽神觉升星 / 升阶、元魂升级 / 觉醒、专精选择 / 升级与装备（源兽）装配 / 吸收经验 / 突破 / 升星：

```bash
# 经验池升级只读预览：当前等级 / 目标等级 / 经验池余额 / 预计消耗
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op levelup --type one --cdp http://127.0.0.1:9333

# 经验池升级执行并回读等级、战力与经验池余额
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op levelup --type one --apply --cdp http://127.0.0.1:9333

# 金币天赋培养只读预览：天赋等级 / 当前天赋战力 / 金币余额 / 今日次数
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent --cdp http://127.0.0.1:9333

# 金币天赋培养执行（服务端拒绝次数限制时不重试）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent --apply --cdp http://127.0.0.1:9333

# 天赋双星星能分配只读预览：星能序列 / 来源与目标属性星数 / 钻石余额（--talent-from-property / --talent-to-property 为属性编号）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent --talent-action star-exchange --talent-from-property 0 --talent-to-property 1 --cdp http://127.0.0.1:9333

# 天赋双星星能重组只读预览：星能序列 / 金币余额
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent --talent-action star-recombine --cdp http://127.0.0.1:9333

# 星神槽升级只读预览：槽位等级 / 上限 / 微灵星元余额 / 预计消耗
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op stargod --slot 0 --stargod-mode step --cdp http://127.0.0.1:9333

# 星神穿戴/替换只读预览
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op stargod --slot 0 --stargod-action equip --stargod-define-id <星神defineId> --cdp http://127.0.0.1:9333

# 星神卸下只读预览
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op stargod --slot 0 --stargod-action unload --cdp http://127.0.0.1:9333

# 星神槽升级执行（step=升一级，max=升到该槽上限）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op stargod --slot 0 --stargod-mode step --apply --cdp http://127.0.0.1:9333

# 星轮点亮只读预览：目标链 / 星迹 / 已点亮数 / 战力与材料余额（默认第一条仍有未点亮星迹的链）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op starwheel --cdp http://127.0.0.1:9333

# 星轮点亮执行（可加 --chain 指定链）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op starwheel --chain 1 --apply --cdp http://127.0.0.1:9333

# 星轮闪耀只读预览（--starwheel-twinkle-chains 必填，逗号分隔链编号）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op starwheel --starwheel-action twinkle --starwheel-twinkle-chains 1,2 --cdp http://127.0.0.1:9333

# 星轮突破只读预览
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op starwheel --starwheel-action breakthrough --cdp http://127.0.0.1:9333

# 源兽神觉升星只读预览（star=升星 / stage=升阶；mode 默认 step，可加 max 升满）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op source --source-part star --source-mode step --cdp http://127.0.0.1:9333

# 源兽神觉升阶只读预览：同时检查背包同名源兽数量
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op source --source-part stage --source-mode step --cdp http://127.0.0.1:9333

# 元魂升级只读预览（--slot 指定元魂槽，--badge-action upgrade|activate）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op badge --slot 0 --badge-action upgrade --cdp http://127.0.0.1:9333

# 专精选择只读预览（需 --proficient-id；--proficient-keep-level 表示切换时保留等级）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op proficient --proficient-action select --proficient-id 1 --cdp http://127.0.0.1:9333

# 专精升级只读预览（--proficient-mode normal|steady）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op proficient --proficient-action upgrade --proficient-mode normal --cdp http://127.0.0.1:9333

# 装备（源兽）装配只读预览（--equipment-define-id 必填，--equipment-level 省略时选仓库最高星级）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-define-id 1 --cdp http://127.0.0.1:9333

# 装备（源兽）吸收经验只读预览（--equipment-materials 必填，格式 defineId:level,...）
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-action absorb --equipment-materials 1:1,7:1 --cdp http://127.0.0.1:9333

# 装备（源兽）突破只读预览
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-action breakthrough --cdp http://127.0.0.1:9333

# 装备（源兽）满经验后升星只读预览
python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-action levelup --cdp http://127.0.0.1:9333
```

- `--op levelup` 的 `--type` 支持 `one` 升 1 级、`ten` 升 10 级、`max` 升到满级；未带 `--apply` 不会调用写接口。
- `--op talent` 默认使用金币随机重分配天赋（可能升也可能降），每次写入前检查满天赋、今日次数与金币余额；服务端 `r=2/3`（今日已疲惫）、`r=35`（钻石消费上限）等拒绝只汇报一次、不重试。`--talent-action star-exchange` 走 `PJXExtension` 的 `2_1_27 {pi,ud:true,dp:"来源属性#目标属性"}`，读取 `petBuild.pro_gifted.starsSequence`（12 项星能序列，索引即属性编号），要求来源属性星数 ≥2、目标属性未满 6 星且来源≠目标，按 `ASSIGN_STAR_ENERGY_DIAMOND` 检查钻石余额（MoneyService 2），写入后回读 `starsSequence` 来源 -1、目标 +1 与钻石扣减；`--talent-action star-recombine` 走 `2_1_27 {pi,ud:false}`，检查金币余额（1000），写入后回读星能序列与金币扣减，不按固定序列变化断言。
- `--op stargod` 通过 `2_4_2` 升级指定星神槽，只允许已解锁槽位；升级消耗 `微灵星元`（item 90），服务端拒绝时不重试，写入后回读槽等级、星神战力与道具余额。`--stargod-action equip|unload` 支持星神穿戴/替换（`2_4_E {pi,si,sl}`）与卸下（`2_4_F {pi,sl}`），穿戴时 `--stargod-define-id` 必填；校验槽位解锁、库存、`starGodUniquePack`、万变格与星神 `changeable` 匹配、同类型重复、不可降到低品质及职业 `limitJobExclusion / limitJobNoAddZdl` 限制，万变星神格不可卸下；写入后回读槽位定义、星神/旧星神库存与战力。
- `--op starwheel` 通过 `2_42_1` 点亮指定星轮链中下一条未点亮星迹（未加 `--chain` 时按链顺序取第一条仍有缺口的链）；按 `AstrolabeService.getTraceDefine` 读取星迹名称、增益与 `lightUpCostMaterials`，逐项检查金豆 / 聚星石 / 聚星精华余额；服务端拒绝时不重试，写入后回读点亮数、战力与材料余额。`--starwheel-action twinkle` 走 `2_42_2 {pi,pos}`，`--starwheel-twinkle-chains` 指定链编号，校验每条链资深星迹已点亮、数量不超过闪耀上限且不重复设置；`--starwheel-action breakthrough` 走 `2_42_5 {pi}`，要求 `isCanAstrolabeBreakthrough`、未突破、所有非专属星迹已点亮，并按 `dictData.astrolabeBreakCosts` 检查突破材料；写入后回读闪耀链 / 突破状态、战力与材料扣减。
- `--op source` 通过 `2_44_1`（升星）/ `2_44_2`（升阶）操作源兽神觉，`--source-part star|stage` + `--source-mode step|max`；按 `SacredEquipmentService.getStarUpgradeMaterial` / `getStageUpgradeMaterial` 汇总每一级消耗，普通材料查 ItemService / MoneyService 余额，源兽材料在页面内按 `defineId` 过滤 `Equipment4PetService.getAllEquipmentArr()` 库存并按等级从低到高选出 `sourceIds`；升阶以 `type=2` 指定目标阶数、目标为满阶时改用 `type=1` 并传 `sourceIds`；服务端拒绝不重试，写入后回读星级/阶数、战力与材料库存变化。
- `--op badge` 通过 `2_40_1`（升级）/ `2_40_2`（觉醒）操作指定元魂槽，`--slot` 为元魂槽编号，`--badge-action upgrade|activate`；升级每次调用提升 1 级，按 `PetBadgeService.getBadgeJobDefine(jobId)` 读取下一级 `materialStrToUpgrade`，觉醒按 `getBadgeExclusiveDefine(exclusiveId)` 读取 `materialStrToActivate`；检查金币（MoneyService 1）与经验元魂（ItemService 1384）等材料余额；无觉醒效果 / 已觉醒 / 已满级会直接阻断；服务端拒绝不重试，写入后回读元魂等级、觉醒状态、战力与材料扣减。
- `--op proficient` 通过 `2_1_U`（选择 / 切换专精）/ `2_1_V`（激活或升级当前专精）操作专精，`--proficient-action select|upgrade`；选择时只允许 `suitProficient` 列表内编号，切换时可加 `--proficient-keep-level` 按 `Cost_Keep` 保留等级并检查潜能果（item 1098）余额；升级按当前等级从专精配置 `proficientinfo.json` 的 `upgrade` / `steady` 消耗组读取潜能果与金币消耗（`--proficient-mode normal|steady`），满级 / 未选择 / 材料不足会阻断；升级结果可能升降或不变，写入后回读专精编号、等级、专精战力与材料扣减，不按固定 +1 断言。
- `--op equipment` 通过 `2_32_2`（装配 / 替换源兽）/ `2_32_7`（吸收源兽经验）/ `2_32_10`（突破）/ `2_32_3`（满经验后升星）操作装备槽，`--equipment-action equip|absorb|breakthrough|levelup`；装配时 `--equipment-define-id` 必填，`--equipment-level` 省略时取仓库中该源兽的最高星级，校验 `canEquip` / 专属适配、仓库库存与同种源兽不可降星替换，替换按 `E4P_ReplaceConfig` 检查金豆（MoneyService 33）余额；吸收经验时 `--equipment-materials` 必填（`defineId:level,...`），读取 `e4p_provideexpinfos.json` 按提供类型计算经验，校验仓库库存、`canAbsorbed` 与待吸收源兽星级不高于当前装备星级，允许部分吸收并预览剩余经验；突破检查 `canBreakThrough(pet)` 与目标 `idAfterBreak`，按 `breakCostStoneNum` 检查突破石（ItemService 1350，材料键 `4:1350`）消耗；升星读取 `e4p_needexpinfos.json`，要求当前经验达到下一星门槛并按配置检查金豆消耗，空槽 / 未满经验 / 满星 / 不满足突破条件 / 材料不足直接阻断；服务端拒绝不重试，写入后回读槽位装备定义、星级经验、仓库库存与材料扣减。
- 只有用户明确指令时才允许 `--apply`；满级、经验池/金币/微灵星元/星轮材料/源兽升阶同名源兽/元魂材料不足/无觉醒效果或已觉醒/专精未选择或不在可选列表/潜能果不足/装备槽位非法或不可装备/仓库缺少目标源兽/经验未满/满星/金豆不足、服务未就绪或写入后回读不一致都会返回非 0，不继续执行。
- 可通过 `--headless --chromium /path/to/chrome` 用保存的账号凭据另起无头会话（可能顶掉现有登录，优先复用 CDP 会话）。
- 升级结果与账号数据只写到仓库外（默认 `../aoqi-cultivate.json`），不提交入库。

### 精灵培养帕累托前沿（本地只读）

需要按账号实际状态决定优先培养哪只精灵时，先只读采集培养状态，再计算非支配前沿：

```sh
python3 scripts/aoqi-cultivation-scan.py --headless --chromium /usr/local/bin/chromium --out ../aoqi-cultivation-state.json
python3 scripts/aoqi-cultivate-pareto.py --state ../aoqi-cultivation-state.json --out ../aoqi-cultivate-pareto.json
```

- 目标向量最大化：当前战力、`powerBreakdown` 各子系统剩余战力缺口总和、星轮未点亮星迹 + 源兽神觉剩余阶数 + 未觉醒元魂专属数；先求非支配前沿，再按当前战力优先做 tie-break。
- 时代识别：从精灵名 `[灵初]` / `[神运]` / `[星迹]` / `[炫彩]` / `[历代]` 解析时代，输出 `eraSummary`（各时代数量、最高/平均战力、前沿数、是否旧时代）与 `crossEraSameBase`（同名本体跨时代时优先最新时代）。默认 `--era-priority latest`：只要拥有最新时代精灵，旧时代全部标记为过时并排除出培养候选（`excludedOlderCount`），只在最新时代内求帕累托前沿；`--era-priority all` 才纳入全时代。
- 培养状态缓存默认有效期 30 分钟（`--max-state-age-minutes`）：打开旧缓存会直接报错退出并提示重新运行 `aoqi-cultivation-scan.py`；只有显式 `--allow-stale` 才允许用过期快照计算。
- 结果同时列出每只前沿精灵可由 `aoqi-cultivate.py` 只读预览的下一步命令，不包含 `--apply`，不调用写接口；具体写入仍需用户点名方案后再执行。
- 用户明确授权自动培养直到材料耗尽或培养完毕时，可运行 `aoqi-cultivate-pareto-auto.py --apply`：按前沿顺序逐只尝试等级、天赋金币、星神槽、星轮点亮/闪耀/突破、源兽神觉升阶、元魂升级/觉醒、专精选择/升级、装备升星/突破；每项在材料或条件阻断后停止该项并继续下一项，单次运行有动作上限，结果只写仓库外。自动流程每次启动先实时扫描并校验时间戳，不使用过期缓存；装备只升星/突破，不自动吸收仓库源兽或替换装备。

### 源兽神觉状态与帕累托选择（本地只读）

做神源兽任选前，可用 `scripts/aoqi-source-scan.py` 只读采集账号在最新两个时代（`[灵初]`、`[神运]`）的源兽神觉状态，再交给 `scripts/aoqi-source-pareto.py` 计算候选源兽的帕累托前沿：

```sh
python3 scripts/aoqi-source-scan.py --cdp http://127.0.0.1:9333 --eras 灵初,神运 --out ../aoqi-source-state.json
python3 scripts/aoqi-source-pareto.py --state ../aoqi-source-state.json --candidate-count 68 --out ../aoqi-source-pareto.json
```

- 扫描只读 `PetDataService.getMyPets` / `PetDataService.viewSinglePet` 的 `petSacredEquipment` 与 `SacredEquipmentService` 配置；仓库先按精灵名过滤时代，只对命中时代精灵逐只读详情，默认跳过旧时代仓库精灵。
- 算法按实际升阶规则建模：`1→2`、`2→3`、`3→4`、`5→6`、`6→7` 需要同名神源兽，`4→5` 消耗潜能果 + 神觉水晶；构造即时战力增量、主力战力、可受益精灵数、剩余缺口等目标向量求帕累托前沿。
- 状态与结果文件只存放在仓库外或已忽略的本地路径，不提交到仓库；具体选什么仍需按 `kind: select` 契约走确认流程。

### 红色星神状态与帕累托选择（本地只读）

做红色星神任选前，可用 `scripts/aoqi-stargod-scan.py` 只读采集账号在最新两个时代（`[灵初]`、`[神运]`）的星神槽位、官方推荐红星与背包库存，再交给 `scripts/aoqi-stargod-pareto.py` 计算候选的帕累托前沿：

```sh
python3 scripts/aoqi-stargod-scan.py --cdp http://127.0.0.1:9333 --eras 灵初,神运 --out ../aoqi-stargod-state.json
python3 scripts/aoqi-stargod-pareto.py --state ../aoqi-stargod-state.json --out ../aoqi-stargod-pareto.json
```

- 扫描只读 `PetDataService.getMyPets` / `PetDataService.viewSinglePet` 的星神槽位、`StarGodItemService` 的星神条目 / 类型职业排除 / 背包库存，以及 `IdealPetService` 的官方推荐红星；仓库先按精灵名过滤时代，默认跳过旧时代仓库精灵。普通槽与万变槽分别记录，避开空槽与万变槽的 getter 异常。
- 算法按实际装备规则判断可受益槽位：普通红星不能进万变格；已装备同类星神时只能替换同类槽；当前没有该类型时可替换任意低品质普通槽或放入空槽；职业排除与唯一限制同样生效。替换沿用槽位等级，空槽新装按 1 级，星神战力按品质与等级表结算。
- 目标向量由账号实际槽位与官方推荐缺口生成：可受益精灵最高当前战力、最高战力可受益精灵的即时星神战力增量、背包可受益精灵最高当前战力、扣除已有库存后的推荐红星缺口、账号内任意可受益槽位的即时星神战力增量最大值、扣除已有库存后的实际可提升槽数、可受益精灵数；先求非支配前沿，再按主力战力优先做 tie-break。
- 状态与结果文件只存放在仓库外或已忽略的本地路径，不提交到仓库；具体选什么仍需按 `kind: select` 契约走确认流程。

匹配与导出：

- 扫描文件里的精灵先按主名 / `aliases` 匹配 `docs/data/spirits-index.json`；统一中点符号（`·` / `•`）、兼容 `(旧)` 后缀、官方名末尾括号形态（如 `不灭者·巴兰(神光)/(神暗)`）按同形态组匹配；同时代内允许一处异体字 / 错字的唯一匹配；仍对不上的列为「未匹配」（多为官方图鉴未收录的纪念萌宠 / 新精灵），不会猜测硬配。
- 「下载求解器候选池」导出 `aoqi-own-pool.json`（`{"schema":"aoqi-own-pool/1","own_pool":[sid...]}`），只包含**已建模**的已拥有精灵，可直接 `python3 sim/solve.py --own-file aoqi-own-pool.json`；已建模 id 清单在 `docs/data/modeled-sids.json`，补完新模型后运行 `python3 scripts/export_modeled.py` 同步。
- 浏览器换设备 / 清缓存后需要重新导入；`aoqi-owned.json` 可留作备份再导入。

### 本地可视化操作服务（可选）

需要走游戏内固定流程（例如只操作点名的精灵养成项）时，可用 `scripts/aoqi-gui.py` 复用 `.aoqi-login/account.json` 起一个只监听 `127.0.0.1` 的常驻 Chromium 会话。操作仍是纯可视化的鼠标 / 键盘动作，不调用活动接口；文字断言默认读取 Laya 画面节点的可见文本与坐标（毫秒级），自动过滤屏外与透明节点，不走全屏 OCR。

依赖：`playwright`、Chromium（见 `requirements-browser.txt`）。只有显式请求截图 OCR 区域时才需要 `Pillow` + `tesseract`（含 `chi_sim` 语言包）。

```sh
python3 scripts/aoqi-gui.py                       # 默认 http://127.0.0.1:8765
python3 scripts/aoqi-gui.py --port 8765 --boot-wait 19
```

- `GET /health`：查看会话是否在线、是否被安全锁定、空闲秒数、文本树是否可用与最近一次状态读取耗时；保活时会同步检查掉线提示。
- `GET /state`：返回当前画面可见且位于视口内的文本节点 `{text, x, y, w, h, order}`，用于快速定位按钮或核对页面。
- `POST /do`：执行一段可视化动作，并返回文字断言结果与 `actions_ms` / `state_ms` / `total_ms` 耗时；支持 `expect`（必须出现）与 `expect_absent`（必须消失）；动作失败时返回 `ok:false`、`error` 以及当前 `visible_texts` 便于定位而无需额外截图。请求示例：

```json
{
  "acts": [
    ["click_text", "星神", 0.15, 3],
    ["wait_text", "星神装备槽", 3]
  ],
  "expect": ["星神槽全满级"],
  "texts": true,
  "check_kick": true
}
```

支持的动作：点击 `[x, y, wait?]`、按文本点击 `["click_text", "文本", wait?, timeout?, options?]`（精确优先，其次取包含该文本的最上层节点；传入 `timeout` 时先轮询等待文本出现；`options` 可传 `{"within":[x,y,w,h], "index":0, "dx":0, "dy":0}`，用于限定区域、同名文本取第几个匹配、或在文本中心基础上偏移点击，例如勾选左侧复选框可传 `dx` 偏移）、等待文本出现/消失 `["wait_text", "文本", timeout?, interval?, options?]` / `["wait_absent", "文本", timeout?, interval?, options?]`、滚轮 `["wheel", x, y, dy, wait?]`、移动 `["move", x, y, wait?]`、按键 `["key", "Enter", wait?]`、输入 `["type", "文本", wait?]`、搜索框一键输入 `["search", x, y, "文本", wait?, options?]`（连续点击两次聚焦搜索框、全选、输入、再单击一次恢复焦点并回车提交；`options` 可传 `{"clear_only": true}` 只清空、`{"submit_click": false}` 跳过提交前点击、`{"first_click_wait": 0.18, "click_wait": 0.2, "type_settle": 0.15, "submit_wait": 0.35}` 调整各步等待）、拖拽 `["drag", x1, y1, x2, y2, wait?, options?]`（默认用单次分步移动，`options` 可传 `{"steps": 12}`；需要逐帧移动时加 `{"per_step": true, "interval": 0.02}`）、等待 `["wait", seconds]`、截图 `["shot", path, wait?]`。固定流程用 `click_text` + `wait_text` 替代固定长等待，页面或弹窗切换后立即继续；同名文本（如左侧页签与右侧按钮都叫「升级」）用 `within` 指定区域，避免点错。游戏搜索框优先用拼音 / 英文（中文输入可能被输入框忽略）。

- 可选的 `ocr` 字段（如 `"ocr": [[0, 0, 400, 120]]`）才运行截图 OCR；全屏 OCR 在复杂游戏画面上可能耗时十几秒，仅在文本树不可用或需要识别图片文字时作为兜底，不要作为每步校验的默认方式。
- `POST /relogin`：重建会话；若检测到「其他地方登录」「连接被断开」「带出了奥奇世界」等提示，会话会自动锁定并拒绝后续动作和自动重登，确认账号空闲后传 `{"force": true}` 才允许重新登录。
- 安全默认值：每次动作后默认读取画面文本树做掉线检测（`--no-kick-check` 可关闭）；只绑定 `127.0.0.1`；不把 `h5_auth_sid` 写入磁盘；凭据仅读取已被 `.gitignore` 忽略的 `.aoqi-login/account.json`。
- 回归测试：`python3 tests/test_aoqi_gui.py` 覆盖同名文本区域消歧、搜索框动作、分步拖拽与掉线检测等纯 Python 逻辑。

### 游戏接口包装（可选，本地调试）

`scripts/aoqi-api.py` 把游戏 H5 前端 `AQLib.ServiceContainer` 下的服务统一包装：接口目录 `docs/data/aqlib-api.json` 记录各服务的方法签名、属性与事件常量，运行时可经 CDP 复用虚拟屏里已登录的游戏页面，按 `服务.方法` 直接调用，无需每次临时探测或重新登录。接口目录可随时用 `dump-catalog` 从运行中的游戏页面重建。

```sh
# 离线查询接口（不需要浏览器）
python3 scripts/aoqi-api.py list --filter Pet
python3 scripts/aoqi-api.py list --methods --filter viewSinglePet
python3 scripts/aoqi-api.py describe PetDataService getMyPets
python3 scripts/aoqi-api.py events --namespace PetDataEvent

# 实时调用（默认连接 http://127.0.0.1:9333，也可用 --cdp 或 AOQI_CDP 指定）
python3 scripts/aoqi-api.py call PetDataService.getMyPets 0 false --max-depth 2 --out /tmp/my-pets.json
python3 scripts/aoqi-api.py call PetDataService.viewSinglePet 314092 --event view_single_pet --out /tmp/pet.json
python3 scripts/aoqi-api.py call PetWarehouseService.viewAllPetInWarehouse --callback --out /tmp/warehouse.json
python3 scripts/aoqi-api.py get FormationService.formationBattlePower

# 从运行中的页面重新生成接口目录
python3 scripts/aoqi-api.py dump-catalog
```

- 参数按 JSON 字面量解析（`0`、`false`、`null`、`["x"]`、`{"k":1}`），解析失败则按普通字符串传入；也可用 `--json-args '[...]'` 一次给出参数数组。
- 返回统一为 `{"ok": true, "value": ...}` 或 `{"ok": false, "error": ...}`；`viewSinglePet` 这类结果靠事件回传的方法用 `--event <事件名>`，回调式方法用 `--callback`（默认把回调追加到参数末尾，可用 `--callback-at` 指定位置）；`--max-depth` / `--max-keys` 控制序列化深度与数量，结果可用 `--out` 写到仓库外。
- 返回对象会同时读取实例的公开 getter（如精灵的 `id`、`raceId`、`name`、`battleProperty`）；确需查看下划线内部字段时加 `--include-private`。
- 默认只做只读查询；会改变账号状态的方法（放生、转移、治疗、上阵、领取等）必须由用户明确要求后再调用，养成仍按游戏内可视化流程操作。
- `--headless` 会使用保存的账号凭据另起无头浏览器，可能顶掉现有登录会话，非必要不要使用；若页面停在“正在加载游戏”且正文/加载资源命中停服画面（“夜已经很深了 / 探险时间”或 `closed/closed*.mix`），接口层会直接报“夜间停服时间（6:00—24:00，周四 6:00—22:00）”，不再误报普通登录超时或反复重登。
- 批量调用请控制节奏（相邻请求间隔约 1 秒），游戏服务端对高频请求有限频。
- Python 中可 `importlib` 加载后使用：`with client:` 内通过 `client.PetDataService.getMyPets(0, False)`、`client.FormationService.get("formationBattlePower")` 调用；`--catalog` 可指定其它接口目录文件。
- 回归测试：`python3 tests/test_aoqi_api.py` 覆盖接口目录结构、参数解析与请求构造。

## 布阵求解器（sim/）

每只精灵单独建一个模型，让程序在给定候选池内搜摆法。纯 Python，无第三方依赖：

```sh
python3 sim/solve.py            # 爬山 + 多起点随机重启，搜索九宫格摆法（结果只在本机打印）
python3 sim/solve.py --own 318831,317791,316740,316429,316481,318792,318875,321610   # 传自己的候选池
python3 tests/test_sim.py       # 自测
```

- `sim/models/<sid>.json`：**一只精灵一份独立模型**。每份含整段技能原文 `skills` + 逐只手工翻译的可执行模型（`normal`/`super`/`triggers`/`revives`/`soul`…）+ `notes`。不做自动翻译——触发时点、条件、目标、联动都在整段原文里，拆片段抽数字会把语义弄丢；全灵初精灵按同样格式逐只补建。
- `sim/engine.py`：固定种子概率战斗引擎。`伤害 = 倍率 × (攻 − 防) + 5% 攻`，叠乘 克制 1.5/1/0.5、伤害提升、受伤降低；面板外暴击/防暴、闪避/命中、格挡/破击按 `--battle-seed` 固定种子掷骰（同种子可复现）；显式 `[暴击蓄力]` 必暴；第 2 大回合起放超杀；速度降序出手；通灵按魂来源累计（[命运渺远] 压制时不通灵）。
- `sim/solve.py`：**候选池不再写死**——默认读 `stages/<stage>.json` 的 `own_pool`，也可用 `--own` / `--own-file` 传你自己的候选池（`--own-file` 可直接用「我的精灵」页导出的 `aoqi-own-pool.json`），`--enemy` 覆盖敌阵。候选配置 ≤400 时逐个枚举配置爬山；更大的池子直接在池上爬山（换位 / 挪空格 / 换人）。候选池里没有模型的精灵会被直接拦下。
- 范围限定：结果只是「你给的候选池 + 这套模型口径」下的较优摆法，不是全灵初精灵池的全局最优，也不是任意己方阵容的最优解。

模型格式、引擎 op 词表与模型边界（面板口径、神运生命 ×10 归一、未建模项）见 [sim/README.md](sim/README.md)。具体关卡的求解结论不写进仓库。

## 来源与免责声明

- 内容整理自百田奥奇传说官网公告、官网精灵大全与数值接口、4399 奥奇传说（页游站）、萌娘百科、百田圈与 B 站 / 百田圈玩家投稿，详见 [sources.md](sources.md)。
- 精灵数值、挑战配置、竞技场环境会随每周五更新变化，请以游戏内与官网最新公告为准。
- 本项目为非官方攻略整理，与百田 / 《奥奇传说》官方无关；如内容有误或过时，欢迎提 Issue 指正。