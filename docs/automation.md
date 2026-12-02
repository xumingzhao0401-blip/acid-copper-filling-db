# 自动化（路线①：沙盒 + 每周导出回仓库）

- 沙盒表 60 天到期不是数据丢失：`harvest.raw_20261202` 可由 docs/bigquery_first_run.md 的收割 SQL 随时重建。
- 每周增量：`.github/workflows/weekly-harvest.yml` 每周一跑，查 publication_date > data/watermark.txt
  的新公开（四组 CPC、七国），题录（不含摘要，摘要可回表重取）写入 data/incremental/inc_<date>.csv，
  推进水位，开 PR 等人审合并。
- 凭证：服务账号 bq-harvester（BigQuery Job User + Data Viewer）的 JSON 密钥存 GitHub Secrets `GCP_SA_KEY`；
  DeepSeek 密钥存 `DEEPSEEK_API_KEY`。两者永不进仓库文件。
- 成本：沙盒/免费额度内，预计 0 元。
