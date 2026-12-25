# 奥奇传说页游攻略（aoqi-guide）

《奥奇传说》**页游**（当前版本：灵初时代）攻略速查项目：Markdown 文档 + 一个可搜索、可筛选的静态攻略站 + 官网全量精灵图鉴存档。

- **在线攻略站**：<https://shushuzn.github.io/aoqi-guide/>
- **精灵图鉴全量存档**：<https://shushuzn.github.io/aoqi-guide/spirits.html>
- **资料更新至**：2026-12-25（攻略）· 2026-12-26（精灵图鉴存档）

> 只收**页游**内容。整理时已剔除《奥奇传说》手游来源（TapTap 官方论坛、4399 手机站等）与手游术语（神曜、灵纹、源起等）。页游每周五版本更新，之后的数值、Buff 与关卡环境可能变化。

## 内容板块

| 板块 | 文档 | 内容 |
| --- | --- | --- |
| 新手开荒 | [guides/beginner.md](guides/beginner.md) | 起步顺序、新手副本与 21 天福利、资源渠道、每周节奏、开荒星神配置 |
| 精灵图鉴与培养 | [guides/spirits.md](guides/spirits.md) | 八大神属性克制速查、极限战斗力榜、11 个职业分工、品级、星神槽与星轮突破、通灵师与主 C |
| PVE 关卡打法 | [guides/pve.md](guides/pve.md) | 灵初时代新机制、挑战通用流程、当周挑战实例（灵初暗龙 / 璨金 / 希望 / 亚咪等）、永恒战场、日常产出 |
| 竞技场 PVP | [guides/pvp.md](guides/pvp.md) | 排位赛换届规则、奖章兑换、2026 冬环境 Buff、破阵思路、平民排位 |
| 精灵图鉴全量存档 | [docs/spirits.html](docs/spirits.html) · [docs/data/spirits-index.json](docs/data/spirits-index.json) | 官网「精灵大全」3552 只精灵逐只抓取：技能表、成长故事、强化推荐、职业 / 属性 / 极限战力 / 极限属性 |

另附：[来源与参考](sources.md)（24 条攻略来源 + 3 条图鉴存档来源，逐条标注日期、链接与用途）。

## 在线攻略站

`docs/` 是 GitHub Pages 站点（纯静态 HTML / CSS / JS，无外部依赖）：

- 24 条攻略卡片，按四个板块分 tab，支持关键词搜索（标题命中会自动展开）
- 常显面板：八大神属性克制速查、官网极限战斗力榜头部 4 只
- 每条攻略可展开看要点、来源日期与原链接
- 「复制提问」/「复制配阵提问」：一键复制提问话术，粘贴到豆包等 AI 助手继续问
- 明暗主题切换（默认跟随系统）
- **精灵图鉴页**（`docs/spirits.html`）：官网精灵大全 3552 只全量存档，按时代（灵初 / 神运 / 星迹 / 炫彩 / 历代）、属性、职业筛选，支持精灵名 / 属性 / 职业 / 日期搜索与排序；点开任意一只可看技能表、强化推荐、成长故事、极限属性、官方图鉴页链接；支持 `#id=322526` 深链直达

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
│   └── archive_spirits.py   # 精灵图鉴全量抓取 / 解析 / 构建脚本（可重跑）
└── docs/                    # GitHub Pages 静态攻略站
    ├── index.html
    ├── style.css
    ├── app.js
    ├── data.js              # window.AOQI_DATA：攻略结构化数据
    ├── spirits.html         # 精灵图鉴页（全量存档检索）
    ├── spirits.css
    ├── spirits.js
    ├── data/
    │   ├── spirits-index.json       # 精灵索引（3552 行）
    │   └── spirits/
    │       ├── 9.json … 129.json    # 按 id // 2500 分桶的完整存档（121 个桶）
    │       └── api-extra.json       # 官方接口额外记录（48 条）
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
| `img` / `url` / `template` | 图鉴图、官网图鉴页、页面模板（`tujian` 新版 / `article` 旧版） |
| `skills[]` | 技能表：分类、技能名（含类型）、特效 |
| `rec` | 强化推荐：星神 / 源兽 / 传说石 / 天赋双星 / 阵型配置等 |
| `story` / `boss` / `evo` | 成长故事、BOSS 打法、神属材料（新版模板） |
| `articleTitle` / `articleTime` / `desc` / `article` | 旧版图鉴文章页的标题、时间、简介与正文 |
| `aliases` | 官网列表给同一 id 挂的其它名字（目前只有 53213 的「玄火」） |

数据文件：

- `docs/data/spirits-index.json`：索引，`cols` 为 `["id","name","era","attr","godAttr","role","power","release","aliases"]`，`rows` 按 id 降序，页面搜索 / 筛选只读这一份。
- `docs/data/spirits/<bucket>.json`：`bucket = id // 2500`，共 121 个桶，每桶 `{"bucket":N,"items":[...]}`；点开详情时按桶按需加载。
- `docs/data/spirits/api-extra.json`：官方数值接口里有、但「精灵大全」列表里没有的 48 条记录（多为 1/2/3 阶形态与未建图鉴页的形态）。

时代 `era` 判定：名字前缀带 `[灵初]` `[神运]` `[星迹]` `[炫彩]` 的直接取该前缀；否则按上线日期划分（≥ 2025-05-27 灵初，≥ 2023-11-21 神运，≥ 2022-05-31 星迹），其余归「历代」。

统计口径：3552 只中 2611 只命中官方数值接口（有职业 / 战力 / 上线日期）；分布为 历代 2508、星迹 345、神运 339、灵初 333、炫彩 27。详情页的精灵图走官网图床缩略参数（`?imageMogr2/thumbnail/320x300!`），加载失败时回退原图。

### 更新存档

```sh
pip install beautifulsoup4 lxml
python3 scripts/archive_spirits.py            # 增量：刷新列表与数值接口，只抓新增精灵页
python3 scripts/archive_spirits.py --refetch  # 全量重抓（3552 页，8 并发实测约 85 秒）
python3 scripts/archive_spirits.py --offline  # 不联网，用 .spirits-cache/ 缓存重建 docs/data
```

脚本把列表页、数值接口与原始 HTML 缓存在仓库根目录的 `.spirits-cache/`（已 gitignore），重建时自动写出索引、分桶文件与 `api-extra.json`；`--date YYYY-MM-DD` 可指定索引的 `updatedAt`（默认北京时间当天）。

### 数据说明与已知限制

- 官方图鉴页有 24 个页面的技能表本身为空（多为皮肤 / 形态页）；3 只 2026-12-21 上线的新精灵技能表还是官网占位文字「敬请期待！」——存档如实保留，页面会标注。
- 941 只 2015 年前的老精灵没有官方数值接口记录，只有图鉴页的文章资料（无职业 / 战力字段）。
- 官网列表把 id `53213` 同时挂了「玄火」「天羽」两个名字（页面实为天羽）：主名取「天羽」，「玄火」存进 `aliases`，搜索「玄火」也能命中。
- 官网列表里「风影」（100140）、「水影」（97653）两条链接指向的是心得页而不是图鉴页，未纳入图鉴存档。
- **极限战力** 取自官方数值接口的 `sword` 字段；未命中接口的老精灵没有战力数据，页面显示「—」。

## 来源与免责声明

- 内容整理自百田奥奇传说官网公告、官网精灵大全与数值接口、4399 奥奇传说（页游站）、萌娘百科、百田圈与 B 站 / 百田圈玩家投稿，详见 [sources.md](sources.md)。
- 精灵数值、挑战配置、竞技场环境会随每周五更新变化，请以游戏内与官网最新公告为准。
- 本项目为非官方攻略整理，与百田 / 《奥奇传说》官方无关；如内容有误或过时，欢迎提 Issue 指正。