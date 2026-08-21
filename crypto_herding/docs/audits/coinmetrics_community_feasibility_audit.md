# Coin Metrics Community API Crypto 数据可行性审计

审计请求时间（UTC）：`2026-07-29T07:45:19.234062+00:00`
API 最新目标日期：`2026-07-28`
数据时区与日界线：UTC；日度 `PriceUSD` 是次日 `00:00 UTC` 固定的当日收盘价。
范围：仅覆盖率与可行性计数；本阶段不计算收益、Rm、CSAD或Eq.3。

## Verdict

**不足以单独构建从 2013 年开始、可证明无 survivorship bias 的多年动态 point-in-time Crypto universe。**

Community API 确实允许无密钥取得 `PriceUSD` 与 `CapMrktCurUSD`，所以 blocker 不是这两个指标的 API entitlement。主要不足是：

1. 目标 catalog 只有 135 个 asset identifiers 同时具备两项日度指标；完整时期并非每个月都达到 30/50 个资产。
2. 162 个已完成月末中，达到至少 30 个的有 107 个（66.05%），达到至少 50 个的有 104 个（64.20%）。
3. 首次达到 30/50 个的 formation month-end 分别为 `2017-08-31` / `2017-11-30`；该月末信息只用于选择下一个月。
4. reference-data 资产 schema 只有 `asset, full_name`，没有 active/inactive/delisted 状态。不能证明 Community API 对退市币的覆盖，也不能把 stale coverage 自动解释为 delisted。
5. timeseries 实际 schema 只有 `CapMrktCurUSD, PriceUSD, asset, time`，没有历史 publication/vintage timestamp；今天下载的历史值不能证明在当时已经发布且从未被回填或修订。
6. catalog 同时包含 aggregate asset、network-specific asset 和迁移前 token identifiers；这些 identifier 不能在没有另行批准的实体映射规则下直接视为互不重复的经济资产。

## 实际可访问范围

- 至少一种 Community 日度 metric 的资产：3078；完整清单见 `data/01_api_catalog/community_daily_assets.csv`。
- Community 日度 metrics：32；名称与资产数见 `data/01_api_catalog/community_daily_metrics.csv`。
- 具备 `PriceUSD` 或 `CapMrktCurUSD` 的资产：138。
- catalog 同时具备两项的资产：135。
- 只有一项的 identifiers：`eos, flow_evm, trx`。
- 两项都更新到 API 最新目标日期的资产：105；其余 33 个为 stale 或缺一项，但这不是官方 lifecycle 分类。
- 最新已完成月末 `2026-06-30` 的下月候选数：107。

`CapMrktCurUSD` 定义为 current supply 的 USD 总值，单位 USD；`PriceUSD` 单位 USD。原始 API 定义保存在 `data/01_api_catalog/target_metric_definitions.csv`。没有使用 `CapMrktEstUSD`、合成市值或第三方 fallback。

## Point-in-time 月度规则

对每个 UTC 日历月末 `t`，只在该**精确日期**同时存在正的 `PriceUSD` 与正的 `CapMrktCurUSD` 时计入；该集合标记为下一个月的候选样本。不会用月内较早日期前向填充月末，也不会用下月信息回填。最新 API 日期若不是月末，不进入已完成月末统计。

## 完整率定义

资产级完整率分母是该 asset identifier 在本次目标 timeseries 中 `first_observed_date` 到 `last_observed_date` 的 UTC 日历天数（含首尾）。price、market-cap 和 joint numerator 分别要求对应值为有限且严格大于零。`first_usable_date` / `last_usable_date` 要求两项在同一天都满足条件。

## 最小数据质量验证

原始 timeseries 行数：356499；asset-date 重复额外键：0（0.00000000%）；资产内乱序：0；缺失必需 schema：0。

- 空 `PriceUSD`：877（0.2460%）
- 空 `CapMrktCurUSD`：16510（4.6311%）
- 非正 `PriceUSD`：0
- 非正 `CapMrktCurUSD`：1056
- 非法 numeric price / market cap：0 / 0
- 非 UTC / 非午夜 timestamp：0 / 0

完整检查表与 rates 见 `data/02_normalized_coverage/audit_summary.csv`。

## Survivorship-bias 风险

本审计观察到历史已经停止更新的 identifiers，也观察到仍更新的 identifiers，但 Community reference-data 没有 lifecycle 字段。因此：

- `fresh_both_on_api_latest` 只能表示目标指标新鲜度，不能证明资产 active；
- stale 不能自动等同 inactive 或 delisted；
- 没有 catalog 记录的退市币是否缺失无法由该 API 证伪；
- 不能从今天的 target catalog 反推每个历史月的完整上市/退市全集。

所以现有结果可用于“当前 Community entitlement 下的覆盖率 feasibility counts”，不能独立证明历史 point-in-time universe 无 survivorship bias。

## 文件与复现

- 原始响应与逐请求 HTTP status/headers/参数/hash：`raw/20260729T074519Z/`
- 资产级目标覆盖：`data/02_normalized_coverage/target_asset_coverage.csv`
- 精确月末 lagged-universe 计数：`data/02_normalized_coverage/monthly_point_in_time_coverage.csv`
- 完整日度 catalog：`data/01_api_catalog/community_daily_asset_metric_catalog.csv`
- 标准化目标日度数据：`data/02_normalized_coverage/target_daily_observations.csv`
- 复现命令：见 `../reproduce/REPRODUCE.md`
