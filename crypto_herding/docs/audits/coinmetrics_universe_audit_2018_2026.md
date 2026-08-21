# Coin Metrics 135 identifiers Universe Audit

研究范围：2018–2026；动态 Top 30 为主、Top 50 为 robustness。
本阶段只处理 identifier identity、研究资格与月末市值排序可构建性；未计算收益、Rm、CSAD 或 Eq.3。

## 决策结果

- 输入 identifiers：135
- `KEEP`：76
- `EXCLUDE`：40
- `MERGE`：19
- 需要后续人工确认的迁移 fragments：10
- 非排除 canonical economic assets：90
- confirmed-clean ranking 最多可用 canonical assets：80

主 universe 假设为非锚定、非重复计数的 economic crypto assets。因此 stablecoins、commodity-backed tokens、wrapped claims、yield-bearing stable claims 和 tokenized funds 被建议排除。这是 research-universe policy，不是 Coin Metrics 数据错误。

## 高置信度合并

- AVAX：`avaxc + avaxp + avaxx`，三条链使用同一 AVAX 价格，市值 components 相加。
- LEO：`leo_eos + leo_eth`，同一可转换经济 token 的多链 supply 相加。
- AAVE：2020-10-10 前使用 `lend`，当日及以后使用 `aave`；不在重叠期相加。
- Polygon：2024-09-04 前使用 `matic_eth`，当日及以后使用 `pol_eth`；不在重叠期相加。
- `bnb_eth` 与 `flow_native` 分别相对 parent `bnb` / `flow` 在重叠期价格和市值完全一致，因此只保留 parent。

Coin Metrics 将无 suffix ticker 定义为 project level、带 network suffix 的 ticker 定义为 network level；可聚合数据应优先使用 project-level parent。具体数值关系见 `data/03_universe_governance/universe_relationship_evidence.csv`。

## 尚未自动纳入的迁移 fragments

ae_eth, aion_eth, btm_eth, eos_eth, icx_eth, nas_eth, qtum_eth, trx_eth, vet_eth, zil_eth

这些 identifiers 的名称表明它们是 Ethereum predecessor/network fragments，但 Community target catalog 没有完整 native successor `CapMrktCurUSD`。在迁移 cutoff 和 successor coverage 未逐项确认前，它们只进入 review-inclusive 上界，不进入 confirmed-clean Top 30/50。

## 2018–2026 可构建性

- 已完成 formation month-ends：102
- confirmed-clean universe 支持 Top 30：102 个月（100.00%），首次为 `2018-01-31`
- confirmed-clean universe 支持 Top 50：91 个月（89.22%），首次为 `2018-12-31`
- Top 30 membership 对 unresolved migration review 不稳定：27 个月
- Top 50 membership 对 unresolved migration review 不稳定或 confirmed 样本不足：100 个月
- confirmed canonical coverage 在最终完整月前终止：17 个；这不能自动解释为 inactive/delisted
- 其中价格继续更新、但市值提前停止：6 个，属于直接可见的 market-cap coverage gaps

每个 formation month-end 的市值只决定下一个月样本。Membership 文件只在当月 confirmed-clean 候选数达到 30 或 50 时写出完整排序；不足时不会伪造或缩小 Top N。

## 输出

- `data/03_universe_governance/universe_identifier_audit.csv`：135 行 KEEP/EXCLUDE/MERGE 决策
- `data/03_universe_governance/canonical_universe_audit.csv`：canonical economic asset 映射
- `data/03_universe_governance/universe_review_required.csv`：待确认迁移 fragments
- `data/03_universe_governance/universe_stale_coverage_review.csv`：提前停止覆盖的 confirmed canonical assets
- `data/03_universe_governance/universe_relationship_evidence.csv`：重叠期价格/市值关系
- `data/04_monthly_universe/monthly_clean_universe_coverage_2018_2026.csv`：月末 Top 30/50 可构建性
- `data/04_monthly_universe/monthly_canonical_market_caps_2018_2026.csv`：仅月末 canonical market caps 和 ranks
- `data/04_monthly_universe/monthly_top30_top50_membership_2018_2026.csv`：完整月份的 lagged membership
