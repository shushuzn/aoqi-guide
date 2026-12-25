# 奥奇传说页游攻略（aoqi-guide）

《奥奇传说》**页游**（当前版本：灵初时代）攻略速查项目：Markdown 文档 + 一个可搜索、可筛选的静态攻略站 + 官网全量精灵图鉴存档（含 3552 张官方头图）+ 截图认精灵工具。

- **在线攻略站**：<https://shushuzn.github.io/aoqi-guide/>
- **精灵图鉴全量存档**：<https://shushuzn.github.io/aoqi-guide/spirits.html>
- **截图识精灵**：<https://shushuzn.github.io/aoqi-guide/scan.html>
- **资料更新至**：2026-12-26（攻略）· 2026-12-26（精灵图鉴存档）

> 只收**页游**内容。整理时已剔除《奥奇传说》手游来源（TapTap 官方论坛、4399 手机站等）与手游术语（神曜、灵纹、源起等）。页游每周五版本更新，之后的数值、Buff 与关卡环境可能变化。

## 内容板块

| 板块 | 文档 | 内容 |
| --- | --- | --- |
| 新手开荒 | [guides/beginner.md](guides/beginner.md) | 起步顺序、新手副本与 21 天福利、资源渠道、每周节奏、开荒星神配置 |
| 精灵图鉴与培养 | [guides/spirits.md](guides/spirits.md) | 八大神属性克制速查、极限战斗力榜、11 个职业分工、品级、星神槽与星轮突破、通灵师与主 C |
| PVE 关卡打法 | [guides/pve.md](guides/pve.md) | 灵初时代新机制、挑战通用流程、当周挑战实例（灵初暗龙 / 璨金 / 希望 / 亚咪 / 灵初温全民挑战第 1 阵 等）、永恒战场、日常产出 |
| 竞技场 PVP | [guides/pvp.md](guides/pvp.md) | 排位赛换届规则、奖章兑换、2026 冬环境 Buff、破阵思路、平民排位 |
| 精灵图鉴全量存档 | [docs/spirits.html](docs/spirits.html) · [docs/data/spirits-index.json](docs/data/spirits-index.json) | 官网「精灵大全」3552 只精灵逐只抓取：技能表、成长故事、强化推荐、职业 / 属性 / 极限战力 / 极限属性 + 官方头图 3552 张 |
| 截图识精灵 | [docs/scan.html](docs/scan.html) · [docs/data/spirits-avatars.json](docs/data/spirits-avatars.json) | 上传游戏布阵 / 仓库截图，点一下或框住方形精灵头像即可认出是哪只精灵（1305 只头像指纹） |
| 布阵求解器 | [sim/README.md](sim/README.md) | 精灵技能原文 → 可执行规则 JSON（全灵初 333 只自动翻译 `sim/rules/lingchu.json` + 本关 16 只手写 `sim/rules/wen1.json`）→ 确定性战斗引擎（`sim/engine.py`）→ 爬山求解（`sim/solve.py`，候选池由 `--own/--own-file` 或关卡文件传入） |

另附：[来源与参考](sources.md)（25 条攻略来源 + 6 条图鉴存档 / 识图来源 + 2 条伤害公式来源，逐条标注日期、链接与用途）。

## 在线攻略站

`docs/` 是 GitHub Pages 站点（纯静态 HTML / CSS / JS，无外部依赖）：

- 25 条攻略卡片，按四个板块分 tab，支持关键词搜索（标题命中会自动展开）
- 常显面板：八大神属性克制速查、官网极限战斗力榜头部 4 只
- 每条攻略可展开看要点、来源日期与原链接
- 「复制提问」/「复制配阵提问」：一键复制提问话术，粘贴到豆包等 AI 助手继续问
- 明暗主题切换（默认跟随系统）
- **精灵图鉴页**（`docs/spirits.html`）：官网精灵大全 3552 只全量存档，按时代（灵初 / 神运 / 星迹 / 炫彩 / 历代）、属性、职业筛选，支持精灵名 / 属性 / 职业 / 日期搜索与排序；点开任意一只可看技能表、强化推荐、成长故事、极限属性、官方图鉴页链接；支持 `#id=322526` 深链直达；卡片与详情弹窗都带官方头图（本地 WebP，加载失败回退官网图床）
- **截图识精灵页**（`docs/scan.html`）：上传游戏内布阵 / 仓库截图，点一下头像或拖一个方框框住方形头像，即列出 Top 8 候选精灵与相似度；点候选直达图鉴详情；支持选择文件、拖拽、粘贴截图

本地预览：

```sh
python3 -m http.server 8080 --directory docs
# 打开 http://localhost:8080/
```

## 目录结构

```text
.
├── README.md
├── sources.md               # 来源与参考清单
├── guides/                  # Markdown 版攻略（四个板块）
│   ├── beginner.md
│   ├── spirits.md
│   ├── pve.md
│   └── pvp.md
├── scripts/
│   ├── archive_spirits.py   # 精灵图鉴全量抓取 / 解析 / 构建脚本（含头图 WebP 转存，可重跑）
│   └── archive_avatars.py   # 用 BWiki 半身像生成「截图识精灵」头像指纹库（可重跑）
├── sim/                     # 布阵求解器：技能原文 → 可执行规则 → 战斗模拟 → 搜索摆法
│   ├── engine.py            # 确定性战斗引擎（伤害/克制/灵盾/通灵/状态/触发）
│   ├── translate.py         # 全灵初 333 只技能原文 → 规则 的自动翻译器
│   ├── rules/wen1.json      # 第 1/15 阵 16 只精灵的手写规则
│   ├── rules/lingchu.json   # 333 只灵初精灵的自动翻译规则（+ lingchu_coverage.json 覆盖率）
│   ├── stages/wen1.json     # 关卡：规则、敌阵站位、己阵候选池、幻元属性变体
│   ├── solve.py             # 爬山 + 多起点随机重启求解（--own/--own-file 传候选池）
│   └── test_sim.py          # 自测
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
    ├── data/
    │   ├── spirits-index.json       # 精灵索引（3552 行）
    │   ├── spirits/
    │   │   ├── 9.json … 129.json    # 按 id // 2500 分桶的完整存档（121 个桶）
    │   │   └── api-extra.json       # 官方接口额外记录（48 条）
    │   ├── thumbs/<bucket>/<id>.webp  # 3552 张官方头图（WebP，约 28 MB）
    │   └── spirits-avatars.json     # 截图识精灵头像指纹库（1305 只，约 1.9 MB）
    ├── icon.svg
    └── .nojekyll
```

站点数据在 `docs/data.js`，文档由同一份数据整理而来；更新攻略时两处一起改。精灵图鉴存档由 `scripts/archive_spirits.py` 生成，不要手改 `docs/data/spirits*`。

## 精灵图鉴全量存档

官网「精灵大全」里**每一只**精灵都有独立记录（**3552 只**，图鉴编号 22707–322526），逐只抓自官网图鉴页 `https://aoqi.100bt.com/jingling/<id>.html`，再用官方数值接口 `http://service.100bt.com/aoqielf/getAll.jsonp` 补齐职业 / 属性 / 极限战力等数值。

每条记录的字段：

| 字段 | 说明 |
| --- | --- |
| `id` / `name` | 图鉴编号与精灵名（含 `[灵初]` 等时代前缀） |
| `era` | 时代：灵初 / 神运 / 星迹 / 炫彩 / 历代 |
| `attr` / `godAttr` / `role` | 属性、神属性、职业（来自官方数值接口） |
| `power` / `release` / `stats` | 极限战力、上线日期、极限属性（生命 / 超物攻 / 超物防 / 超魔攻 / 超魔防 / 速度） |
| `img` / `url` / `template` | 官网图鉴图 URL、官网图鉴页、页面模板（`tujian` 新版 / `article` 旧版） |
| `thumb` | 本地头图相对路径 `thumbs/<bucket>/<id>.webp`（官网精灵大全列表的缩略图，3552 只全有） |
| `skills[]` | 技能表：分类、技能名（含类型）、特效 |
| `rec` | 强化推荐：星神 / 源兽 / 传说石 / 天赋双星 / 阵型配置等 |
| `story` / `boss` / `evo` | 成长故事、BOSS 打法、神属材料（新版模板） |
| `articleTitle` / `articleTime` / `desc` / `article` | 旧版图鉴文章页的标题、时间、简介与正文 |
| `aliases` | 官网列表给同一 id 挂的其它名字（目前只有 53213 的「玄火」） |

数据文件：

- `docs/data/spirits-index.json`：索引，`cols` 为 `["id","name","era","attr","godAttr","role","power","release","aliases"]`，`rows` 按 id 降序，页面搜索 / 筛选只读这一份。
- `docs/data/spirits/<bucket>.json`：`bucket = id // 2500`，共 121 个桶，每桶 `{"bucket":N,"items":[...]}`；点开详情时按桶按需加载。
- `docs/data/spirits/api-extra.json`：官方数值接口里有、但「精灵大全」列表里没有的 48 条记录（多为 1/2/3 阶形态与未建图鉴页的形态）。
- `docs/data/thumbs/<bucket>/<id>.webp`：官方头图 3552 张（与分桶同规则 `bucket = id // 2500`），来自官网精灵大全列表的懒加载缩略图地址（`dsrc`，约 140×130 / 104×102 PNG），原样保留透明通道转存 WebP（质量 80）；图鉴卡片 52×48、详情弹窗原尺寸展示。
- `docs/data/spirits-avatars.json`：截图识精灵的头像指纹库（schema `aoqi-spirits-avatars/1`，1305 只，见下节）。

时代 `era` 判定：名字前缀带 `[灵初]` `[神运]` `[星迹]` `[炫彩]` 的直接取该前缀；否则按上线日期划分（≥ 2025-05-27 灵初，≥ 2023-11-21 神运，≥ 2022-05-31 星迹），其余归「历代」。

统计口径：3552 只中 2611 只命中官方数值接口（有职业 / 战力 / 上线日期）；分布为 历代 2508、星迹 345、神运 339、灵初 333、炫彩 27。图鉴页卡片与详情弹窗的图优先用本地头图（`thumb` 字段）；只有本地头图缺失或加载失败时，详情弹窗才回退官网图床缩略图（`img` + `?imageMogr2/thumbnail/320x300!`），再失败隐藏。

### 更新存档

```sh
pip install beautifulsoup4 lxml
python3 scripts/archive_spirits.py            # 增量：刷新列表与数值接口，只抓新增精灵页
python3 scripts/archive_spirits.py --refetch  # 全量重抓（3552 页，8 并发实测约 85 秒）
python3 scripts/archive_spirits.py --offline  # 不联网，用 .spirits-cache/ 缓存重建 docs/data
```

脚本把列表页、数值接口与原始 HTML 缓存在仓库根目录的 `.spirits-cache/`（已 gitignore），重建时自动写出索引、分桶文件与 `api-extra.json`；`--date YYYY-MM-DD` 可指定索引的 `updatedAt`（默认北京时间当天）。头图原图缓存在 `.spirits-cache/thumbs_raw/`，转 WebP 时按 mtime 判断是否需要重转，`--offline` 也会把缓存里的头图转进 `docs/data/thumbs/`。

### 截图识精灵（头像指纹）

游戏内布阵 / 仓库界面的方形精灵头像是独立素材，和官网列表那 140×130 的头图不是同一张图（裁切、配色、画风都有差异，直接比对认不出来）。所以识图库改用 **BWiki（wiki.biligame.com/aoqi）的"精灵半身像"**（游戏内头像就是半身像的方形脸部裁切）生成指纹：

- 匹配方法：把用户框出的方形头像取中心 72%（避开四角属性圆标 / 皮 / 灵 徽标）缩成 8×8 块平均 RGB（192 维）；库中每只精灵预先按 6 组候选裁剪生成 6 组 192 维向量，比对时取最高相似度（`1 − 平均绝对差 / 255`），按相似度排序取 Top 8。
- 覆盖：**1305 只**精灵（BWiki 有半身像且名字能对上的）。官网 3552 只里没有半身像的老精灵、皮肤、异形头像识别不到。
- 页面给了每只候选的相似度与档位（≥90% 很像 / ≥86% 较像 / 否则不确定），低于 84% 会提示重新框；点候选跳 `spirits.html#id=<id>` 看技能与数值。
- 不读文字：游戏字体 OCR 不可靠，匹配纯靠画面。
- 生成 / 更新：`python3 scripts/archive_avatars.py`（BWiki 会对短时间内的批量请求返回 HTTP 567 限流，脚本已做退避重试）；`--refetch` 忽略缓存全量重抓，`--offline` 只用 `.avatars-cache/` 缓存重建 JSON。
- 版权：半身像素材版权归百田 / 《奥奇传说》官方所有，本项目只存 8×8 低维颜色指纹用于识别检索，不存原图。

### 数据说明与已知限制

- 官方图鉴页有 24 个页面的技能表本身为空（多为皮肤 / 形态页）；3 只 2026-12-21 上线的新精灵技能表还是官网占位文字「敬请期待！」——存档如实保留，页面会标注。
- 941 只 2015 年前的老精灵没有官方数值接口记录，只有图鉴页的文章资料（无职业 / 战力字段）。
- 官网列表把 id `53213` 同时挂了「玄火」「天羽」两个名字（页面实为天羽）：主名取「天羽」，「玄火」存进 `aliases`，搜索「玄火」也能命中。
- 官网列表里「风影」（100140）、「水影」（97653）两条链接指向的是心得页而不是图鉴页，未纳入图鉴存档。
- **极限战力** 取自官方数值接口的 `sword` 字段；未命中接口的老精灵没有战力数据，页面显示「—」。
- **头图** 是官网精灵大全列表的缩略图（140×130 或 104×102 带透明 PNG 转 WebP），不是高清立绘；高清原图仍走官网图床（`img` 字段）。
- **截图识精灵** 只覆盖有 BWiki 半身像的 1305 只精灵；只在布阵 / 仓库那种"方形半身头像"上效果最好，活动界面的脸部特写头像（如"奖励多选一"）或裁剪很紧的图准确率会低。识别不读精灵名字文字，也不识别截图里的其他元素。

## 布阵求解器（sim/）

把技能原文翻成**机器可执行的规则**，让程序在给定候选池内搜摆法。纯 Python，无第三方依赖：

```sh
python3 sim/translate.py        # 全灵初 333 只：技能原文 → 规则（lingchu.json）+ 覆盖率报告
python3 sim/solve.py            # 爬山 + 多起点随机重启，搜索九宫格摆法（结果只在本机打印）
python3 sim/solve.py --own 318831,317791,316740,316429,316481,318792,318875,321610   # 传自己的候选池
python3 sim/test_sim.py         # 自测
```

- `sim/translate.py` → `sim/rules/lingchu.json`：**全灵初 333 只**的自动翻译规则。普攻/超杀（倍率/目标数/横纵排/物魔）翻全 284 只 full；能自动建模的效果句覆盖 85 只（受伤降低 42 条 + 生命上限提升 10 条 + 复生 13 只 + 通灵魂阈值 31 只）；没建模的 2629 条句子原样留在 `parse.unparsed`，覆盖率见 `lingchu_coverage.json`。
- `sim/rules/wen1.json`：第 1/15 阵 16 只精灵的人工规则卡（普攻/超杀倍率 + `triggers` 时机/条件/效果列表 + `notes` 写明省略了什么）。
- `sim/engine.py`：确定性战斗引擎。`伤害 = 倍率 × (攻 − 防) + 5% 攻`，叠乘 克制 1.5/1/0.5、伤害提升、受伤降低；不算暴击 / 格挡 / 闪避；第 2 大回合起放超杀；速度降序出手；通灵按魂来源累计（[命运渺远] 压制时不通灵）。
- `sim/solve.py`：**候选池不再写死**——默认读 `stages/<stage>.json` 的 `own_pool`，也可用 `--own` / `--own-file` 传你自己的候选池，`--enemy` 覆盖敌阵，`--rules` 换规则文件。候选配置 ≤400 时逐个枚举配置爬山；更大的池子（如全量规则里挑 20 只）直接在池上爬山（换位 / 挪空格 / 换人）。
- 范围限定：自动翻译只认「明确句式 + 无条件数值」，没建模的效果不计入；结果只是「你给的候选池 + 这套规则口径」下的较优摆法，不是全灵初精灵池的全局最优，也不是任意己方阵容的最优解。

规则格式、自动翻译覆盖率与模型边界（面板口径、神运生命 ×10 归一、省略项）见 [sim/README.md](sim/README.md)。具体关卡的求解结论不写进仓库。

## 来源与免责声明

- 内容整理自百田奥奇传说官网公告、官网精灵大全与数值接口、4399 奥奇传说（页游站）、萌娘百科、百田圈与 B 站 / 百田圈玩家投稿，详见 [sources.md](sources.md)。
- 精灵数值、挑战配置、竞技场环境会随每周五更新变化，请以游戏内与官网最新公告为准。
- 本项目为非官方攻略整理，与百田 / 《奥奇传说》官方无关；如内容有误或过时，欢迎提 Issue 指正。