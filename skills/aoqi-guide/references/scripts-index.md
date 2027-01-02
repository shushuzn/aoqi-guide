# 脚本与目录索引

返回主文档：[SKILL.md](../SKILL.md)

本文件维护「功能 → 脚本 → 测试」轻量索引：每个 `scripts/*.py` 必须在此登记，并标明对应测试或手工/校验入口；每个 `tests/test_*.py` 必须在 [tests/README.md](../../../tests/README.md) 登记。脚本完整参数与协议细节查
  `python3 scripts/<脚本> --help` 或对应主题 reference。

脚本专题补充说明（活动/进化工具、模拟器求解参数）与仓库目录/模拟器文件表见 [仓库目录与补充说明](repo-reference.md)。

## 问题关键词快速定位

| 关键词 / 问题 | 优先查看 | 对应测试 |
| --- | --- | --- |
| 天赋培养、经验池、升级、经验果转换 | `scripts/aoqi-cultivate.py` | `tests/test_aoqi_cultivate.py` |
| 自动培养、帕累托、培养策略契约、短批次、金币天赋目标值、无用精灵卸下星神 | `scripts/aoqi-cultivate-pareto.py`、`aoqi/cultivation/cultivation_policy.py`、`scripts/aoqi-cultivate-pareto-auto.py`、`scripts/aoqi-cultivate-unload.py` | `tests/test_aoqi_cultivate_pareto.py`、`tests/test_aoqi_cultivation_policy.py`、`tests/test_aoqi_cultivate_pareto_auto.py`、`tests/test_aoqi_cultivate_unload.py` |
| 培养状态扫描、天赋/星神/星轮/元魂/专精/装备状态 | `scripts/aoqi-cultivation-scan.py` | `tests/test_aoqi_cultivation_scan.py` |
| 星神、星轮、星神推荐与红色星神选择 | `scripts/aoqi-cultivate.py`、`scripts/aoqi-stargod-scan.py`、`scripts/aoqi-stargod-pareto.py` | `tests/test_aoqi_cultivate_stargod.py`、`tests/test_aoqi_stargod_scan.py`、`tests/test_aoqi_stargod_pareto.py` |
| 源兽神觉、徽章、专精、装备 | `scripts/aoqi-cultivate.py`、`scripts/aoqi-source-scan.py`、`scripts/aoqi-source-pareto.py` | `tests/test_aoqi_cultivate_source.py`、`tests/test_aoqi_cultivate_equipment.py`、`tests/test_aoqi_source_scan.py`、`tests/test_aoqi_source_pareto.py` |
| 下一步建议、可领取汇总、快照新鲜度、失败关卡阻断 | `scripts/aoqi-next-step.py` | `tests/test_aoqi_next_step.py` |
| 活动领取、回归兑换、月福利、联盟/排位/永恒战场商店、逐梦之途、永恒战场、离线阵容 | `scripts/aoqi-activity.py`、`scripts/aoqi-newbietraining.py`、`scripts/aoqi-eternalbattlefield.py`、`scripts/aoqi-eternalbattlefield-shop.py`、`scripts/aoqi-urc.py`、`scripts/aoqi-reback-exchange-plan.py` | `tests/test_aoqi_activity.py`、`tests/test_aoqi_newbietraining.py`、`tests/test_aoqi_eternalbattlefield.py`、`tests/test_aoqi_eternalbattlefield_shop.py` |
| 未包装活动统一扩展接入、全量入口归属审计、可能仍在期实时分流、未引用 AQLib 服务目录/调用与策略同步 | `scripts/aoqi-activity-extended.py`、`scripts/aoqi-activity-coverage.py`、`scripts/aoqi-activity-live.py`、`scripts/aoqi-service-content.py`、`scripts/aoqi-service-policy-sync.py` | `tests/test_aoqi_activity_extended.py`、`tests/test_aoqi_activity_coverage.py`、`tests/test_aoqi_activity_live.py`、`tests/test_aoqi_service_content.py`、`tests/test_aoqi_service_policy_sync.py` |
| 精灵图鉴、获得方式、开启进化入口、图鉴入口活动不在线 | `scripts/aoqi-pet-dict.py` | `tests/test_aoqi_pet_dict.py` |
| 契约兽绑定、解绑、契约材料、金币契约费用 | `scripts/aoqi-contract.py` | `tests/test_aoqi_contract.py` |
| 每日签到、签到任选奖励、今日/本周活跃度奖励 | `scripts/aoqi-daily.py` | `tests/test_aoqi_daily.py` |
| 月福利中心日/周钻石任务、每日任务动作补齐 | `scripts/aoqi-diamond-task.py` | `tests/test_aoqi_diamond_task.py` |
| 荣誉勋章、成就等级奖励、荣誉等级奖励 | `scripts/aoqi-honor-medal.py` | `tests/test_aoqi_honor_medal.py` |
| 阵型方案列表、切换当前方案、重命名方案 | `scripts/aoqi-formation.py` | `tests/test_aoqi_formation.py` |
| 排位赛状态、守阵校验、匹配准备出战、单局排位、超时取消 | `scripts/aoqi-qualifying.py` | `tests/test_aoqi_qualifying.py` |
| 经典/传奇竞技场状态、对手守阵、单次挑战、排名达标奖励、次数与守阵门禁 | `scripts/aoqi-arena.py` | `tests/test_aoqi_arena.py` |
| 邮件、离线附件、一键领附件、标记已读、删除邮件 | `scripts/aoqi-mail.py` | `tests/test_aoqi_mail.py` |
| 精灵治疗、跟随精灵、修改精灵名 | `scripts/aoqi-pet-basic.py` | `tests/test_aoqi_pet_basic.py` |
| 精灵多形态切换、形态组、切换形态 | `scripts/aoqi-multiform.py` | `tests/test_aoqi_multiform.py` |
| VIP 每周礼包、VIP 每月礼包、礼包领取状态 | `scripts/aoqi-vipgift.py` | `tests/test_aoqi_vipgift.py` |
| 充VIP兑豪礼、V币兑换指定精灵金钻极品、组队兑钻花钻个人档位（源兽神觉满星/精灵三选一） | `scripts/aoqi-vipdiamond-events.py` | `tests/test_aoqi_vipdiamond_events.py` |
| 精灵皮肤、皮肤切换、体验卡、皮肤购买/兑换、分享奖励 | `scripts/aoqi-petskin.py` | `tests/test_aoqi_petskin.py` |
| 精灵领取、候选核验、进化、仓库取回、官方挑战攻略、黑金但丁/星绛挑战 | `scripts/aoqi-challenge-candidates.py`、`scripts/aoqi-claim-check.py`、`scripts/aoqi-claim-apply.py`、`scripts/aoqi-pet-evo.py`、`scripts/aoqi-lingchu-challenge.py` | `tests/test_aoqi_challenge_candidates.py`、`tests/test_aoqi_claim_check.py`、`tests/test_aoqi_claim_apply.py`、`tests/test_aoqi_lingchu_challenge.py` |
| 外部攻略阵容核对、拥有/可用状态口径、目标进化前置隔离 | `scripts/aoqi-lineup-audit.py`、`aoqi/pet/pet_status.py` | `tests/test_aoqi_lineup_audit.py` |
| 挑战选哪个、公开候选池、获取方式分类、统一拥有统计、本地评分一致 | `scripts/export_challenge_pool.py`、`docs/challenge-rank.js`、`docs/owned.js` | `tests/test_challenge_picker.py` |
| 挑战瓶颈、失败培养计划、目标加权、桥接候选 | `scripts/aoqi-challenge-bridge.py`、`scripts/aoqi-cultivate-pareto.py`、`scripts/aoqi-newbietraining-loop.py` | `tests/test_aoqi_challenge_bridge.py`、`tests/test_aoqi_cultivate_pareto.py`、`tests/test_aoqi_newbietraining_loop.py` |
| 账号扫描、缓存刷新、拥有精灵、操作门禁 | `scripts/aoqi-scan.py`、`scripts/aoqi-refresh.py`、`scripts/aoqi-preclaim-refresh.py`、`scripts/aoqi-op-guard.py` | `tests/test_aoqi_scan.py`、`tests/test_aoqi_refresh.py`、`tests/test_aoqi_preclaim_refresh.py`、`tests/test_aoqi_op_guard.py` |
| 背包/仓库整理、模拟画像导出 | `scripts/aoqi-pet-organize.py`、`scripts/aoqi-sim-profile.py` | `tests/test_aoqi_pet_organize.py`、`tests/test_aoqi_sim_profile.py` |
| 官方进化配置生成、已建模 id 导出 | `scripts/fetch_h5_evo_config.py`、`scripts/export_modeled.py` | `tests/test_fetch_h5_evo_config.py`、`tests/test_export_modeled.py` |
| 挑战、本地确认、模拟器、求解器、战报回放门禁、开场动作解析 | `scripts/aoqi-challenge.py`、`scripts/aoqi-newbietraining-loop.py`、`sim/engine.py`、`sim/solve.py`（默认预剔除 transform 可达占位模型，输出 `blockReasons/candidateStats`）、`sim/confirm.py`（回放摘要强校验、关卡 `own_contracts` 校验）、`sim/replay_gate.py`（摘要含 `stage/battleLogSha256/profileFiles`、完整档案与 `own_contracts` 站位校验）、`sim/log_events.py` | `tests/test_aoqi_challenge.py`、`tests/test_sim.py`、`tests/test_sim_solve.py`、`tests/test_sim_confirm.py`、`tests/test_sim_replay_gate.py` |
## 脚本 → 测试索引

明细按领域拆分，登记项合并校验；每个 `scripts/*.py` 必须在下列任一索引中登记：

- [活动、商店与挑战脚本](index-activity.md)：活动奖励、挑战闭环、商店兑换与战斗类脚本的用途和测试入口。
- [账号与养成脚本](index-account.md)：账号扫描、每日/活动操作、精灵养成与资源规划类脚本的用途和测试入口。
- [公共模块、门禁与归档脚本](index-core.md)：公共模块、操作/挑战门禁、离线归档与校验入口的用途和测试入口。
