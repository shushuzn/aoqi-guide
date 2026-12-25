# 奥奇传说页游攻略（aoqi-guide）

《奥奇传说》**页游**（当前版本：灵初时代）攻略速查项目：Markdown 文档 + 一个可搜索、可筛选的静态攻略站。

- **在线攻略站**：<https://shushuzn.github.io/aoqi-guide/>
- **资料更新至**：2026-12-25（页游每周五版本更新，之后的数值、Buff 与关卡环境可能变化）

> 只收**页游**内容。整理时已剔除《奥奇传说》手游来源（TapTap 官方论坛、4399 手机站等）与手游术语（神曜、灵纹、源起等）。

## 内容板块

| 板块 | 文档 | 内容 |
| --- | --- | --- |
| 新手开荒 | [guides/beginner.md](guides/beginner.md) | 起步顺序、新手副本与 21 天福利、资源渠道、每周节奏、开荒星神配置 |
| 精灵图鉴与培养 | [guides/spirits.md](guides/spirits.md) | 八大神属性克制速查、极限战斗力榜、11 个职业分工、品级、星神槽与星轮突破、通灵师与主 C |
| PVE 关卡打法 | [guides/pve.md](guides/pve.md) | 灵初时代新机制、挑战通用流程、当周挑战实例（灵初暗龙 / 璨金 / 希望 / 亚咪等）、永恒战场、日常产出 |
| 竞技场 PVP | [guides/pvp.md](guides/pvp.md) | 排位赛换届规则、奖章兑换、2026 冬环境 Buff、破阵思路、平民排位 |

另附：[来源与参考](sources.md)（24 条来源，逐条标注日期、链接与用途）。

## 在线攻略站

`docs/` 是 GitHub Pages 站点（纯静态 HTML / CSS / JS，无外部依赖）：

- 24 条攻略卡片，按四个板块分 tab，支持关键词搜索（标题命中会自动展开）
- 常显面板：八大神属性克制速查、官网极限战斗力榜头部 4 只
- 每条攻略可展开看要点、来源日期与原链接
- 「复制提问」/「复制配阵提问」：一键复制提问话术，粘贴到豆包等 AI 助手继续问
- 明暗主题切换（默认跟随系统）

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
└── docs/                    # GitHub Pages 静态攻略站
    ├── index.html
    ├── style.css
    ├── app.js
    ├── data.js              # window.AOQI_DATA：攻略结构化数据
    ├── icon.svg
    └── .nojekyll
```

站点数据在 `docs/data.js`，文档由同一份数据整理而来；更新攻略时两处一起改。

## 来源与免责声明

- 内容整理自百田奥奇传说官网公告、4399 奥奇传说（页游站）、萌娘百科、百田圈与 B 站 / 百田圈玩家投稿，详见 [sources.md](sources.md)。
- 精灵数值、挑战配置、竞技场环境会随每周五更新变化，请以游戏内与官网最新公告为准。
- 本项目为非官方攻略整理，与百田 / 《奥奇传说》官方无关；如内容有误或过时，欢迎提 Issue 指正。