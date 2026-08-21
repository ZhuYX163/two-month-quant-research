# LinkedIn post

This summer, I thought a quantitative-finance project would mostly be about finding a strategy. Two months later, my biggest lesson is that the hardest and most important work often happens before the model: defining what the data actually represents, deciding when each variable becomes observable, and knowing when the evidence is not strong enough to support a claim.

I began by studying post-earnings announcement drift (PEAD). I built an eight-stock pipeline that collected earnings dates and adjusted prices, then calculated four-day cumulative abnormal returns around each announcement. The calculation worked, but a broader audit exposed the real constraint: the free data did not provide the point-in-time historical market equity and security-universe information needed for a defensible replication. Instead of quietly replacing those inputs with synthetic approximations, I documented the limitation and stopped that branch at the feasibility stage.

I then reproduced a traditional cross-sectional absolute deviation (CSAD) herding test for the U.S. market. Using 49 value-weighted industry portfolios and 5,043 daily observations, I calculated the daily market return and dispersion, then estimated the paper's nonlinear Eq. (3) with OLS and Newey-West/HAC inference. The result did not show traditional herding evidence in the U.S. sample, which was qualitatively consistent with the paper.

Finally, I extended the same methodology to Crypto using Coin Metrics Community data. This required much more data engineering than I expected. I audited 3,078 identifiers, documented KEEP/EXCLUDE/MERGE decisions, created 80 confirmed-clean canonical assets, and formed dynamic Top 30 and Top 50 universes using the previous month-end market capitalization. I used strict complete-day rules, with no forward-filling or same-month substitutions.

The final Crypto coefficients were positive and statistically insignificant in both samples. That does not prove that Crypto never exhibits herding; it means this pre-specified test did not find traditional herding evidence in the governed sample. Learning to state that boundary clearly was one of the most valuable parts of the project.

I also learned how to use AI more carefully: as a research and coding assistant, not as a substitute for methodological decisions. I challenged assumptions, froze rules before reading results, traced variables back to their economic meaning, and used tests and audit files to verify each stage. The curated public package passes 84 automated checks; two source-data integration checks are intentionally skipped until the official Fama/French CSV is downloaded.

My next focus is strengthening the engineering side of quantitative work: writing API data collectors, designing reliable local datasets, and improving my algorithms and data-structure skills. I also plan to study the derivation of the Kelly criterion,

`f* = arg max_f E[log(1 + fR)]`,

to better understand how a research signal connects to capital allocation and long-run growth.

This project did not end with a profitable trading rule. It gave me something more useful at this stage: a much clearer picture of how quantitative research, data engineering, and quantitative development fit together—and how much care is required to move from an interesting idea to reproducible evidence.
