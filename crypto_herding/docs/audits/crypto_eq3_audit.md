# Crypto Eq.3 Herding-Effect Audit

## 结论

Top 30主样本和Top 50稳健性样本的`c3`均为正且在5%水平不显著。按照回归前冻结的判定规则，本研究没有在任一预设universe中找到传统CSAD Eq.3所要求的herding-effect证据。

这不是证明整个Crypto市场不存在herding；结论只适用于Coin Metrics Community可观察、经过治理并采用严格完整日规则的动态Top 30/50样本。

## 公式与推断

`CSAD_t = c0 + c1*Rm_t + c2*abs(Rm_t) + c3*Rm_t^2 + error_t`

- Top 30是主结果；Top 50仅作robustness。
- Herding evidence事先定义为`c3 < 0`且双侧HAC `p < 0.05`。
- 两个样本均使用calendar-aware Newey-West HAC、Bartlett weights、lag 8、有限样本修正和Student-t推断。
- 没有winsorize、事后删除极端日或调整显著性标准。

## 结果表

| Universe | Role | N | c3 | HAC SE | HAC t | HAC p | 95% HAC CI | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Top 30 | primary | 2,952 | 0.000519982 | 0.000395625 | 1.3143 | 0.1888 | [-0.000255747, 0.001295712] | insufficient_evidence |
| Top 50 | robustness | 2,589 | 0.000549570 | 0.000461868 | 1.1899 | 0.2342 | [-0.000356100, 0.001455240] | insufficient_evidence |

## 样本与时间

- Top 30：2018-02-01至2026-06-30，共2,952天。
- Top 50：2019-01-01至2026-06-30，共2,589天。
- 日期为UTC calendar dates；当日变量只能在当日Coin Metrics价格可得后形成。
- 2020年1月因LEO component冲突整月没有纳入日期；calendar-aware HAC不会跨越该缺口构造虚假相邻lag。
- 本阶段是描述性与推断性的herding检验。

## 最大影响日期（只披露，不删除）

### Top 30

- 2022-11-08: Cook's distance 0.095594; Rm -18.993745%; CSAD 9.375740%; residual 4.774756%
- 2020-03-12: Cook's distance 0.086017; Rm -48.182779%; CSAD 9.550677%; residual -0.234187%
- 2025-10-10: Cook's distance 0.065476; Rm -21.569700%; CSAD 8.255941%; residual 3.233122%
- 2022-11-09: Cook's distance 0.058851; Rm -21.547373%; CSAD 8.089832%; residual 3.070699%
- 2018-02-05: Cook's distance 0.037146; Rm -24.453865%; CSAD 3.580337%; residual -1.922976%
- 2022-05-11: Cook's distance 0.031263; Rm -20.512560%; CSAD 7.278329%; residual 2.429461%
- 2021-05-24: Cook's distance 0.026528; Rm 22.985136%; CSAD 5.839816%; residual -1.249432%
- 2023-07-13: Cook's distance 0.024095; Rm 9.199480%; CSAD 7.954295%; residual 4.161092%
- 2018-02-06: Cook's distance 0.019380; Rm 18.326202%; CSAD 4.389609%; residual -1.563614%
- 2021-06-21: Cook's distance 0.018539; Rm -22.912060%; CSAD 3.702371%; residual -1.543006%

### Top 50

- 2020-03-12: Cook's distance 4.169210; Rm -52.559478%; CSAD 9.873696%; residual -0.995863%
- 2025-10-10: Cook's distance 0.081493; Rm -21.341709%; CSAD 8.698004%; residual 3.540667%
- 2021-01-28: Cook's distance 0.035728; Rm 11.426165%; CSAD 7.955359%; residual 3.515101%
- 2021-01-06: Cook's distance 0.026775; Rm 9.151956%; CSAD 7.831361%; residual 3.914373%
- 2022-11-09: Cook's distance 0.026161; Rm -22.498790%; CSAD 7.208105%; residual 1.858161%
- 2021-05-19: Cook's distance 0.024241; Rm -34.915284%; CSAD 8.230346%; residual 0.720937%
- 2022-11-10: Cook's distance 0.022442; Rm 17.254566%; CSAD 4.130412%; residual -1.676851%
- 2022-11-08: Cook's distance 0.020512; Rm -18.664458%; CSAD 6.823812%; residual 2.106487%
- 2020-09-05: Cook's distance 0.018872; Rm -12.808033%; CSAD 6.703001%; residual 2.920727%
- 2022-05-11: Cook's distance 0.014998; Rm -21.720803%; CSAD 6.701865%; residual 1.481586%

## 必须保留的限制

- Complete-case删除可能不是随机缺失；AVAX/LEO代表价格仍是未执行的替代设计。
- Community API缺少完整inactive/delisted生命周期和历史vintage记录，样本不能称为整个市场的survivorship-bias-free universe。
- Top 50覆盖起点晚于Top 30，两者不是完全相同日期范围。
- 结果是统计关联证据，不是因果结论。
- 研究范围在Eq.3统计推断处结束。
