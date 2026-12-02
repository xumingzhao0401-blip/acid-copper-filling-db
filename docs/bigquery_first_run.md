# BigQuery 首跑指南（免信用卡的沙盒路线）

Google Patents 的批量数据在 BigQuery 公共数据集 `patents-public-data.patents.publications`。
网页/XHR 接口有反自动化限制，不适合批量；BigQuery 是官方给机器用的口。

## 用户侧只需点几下（一次性）

1. 打开 https://console.cloud.google.com/bigquery ，用 Google 账号登录。
2. 若没有项目，新建一个项目（任意名，如 `plating-db`）。**BigQuery 沙盒模式不需要绑信用卡**：
   每月 1 TB 查询量免费额度，对本项目量级足够。
3. 把下面「计数 SQL」粘进查询编辑器运行 → 得到漏斗第一层真实数字（先计数、后拉全量，避免盲目扫描）。

## 计数 SQL（先跑这个看量级）

```sql
-- CPC=镀铜 C25D3/38，2000 年后，各国公开量与专利族数
SELECT country_code,
       COUNT(*) AS publications,
       COUNT(DISTINCT family_id) AS families
FROM `patents-public-data.patents.publications`
WHERE publication_date >= 20000101
  AND EXISTS (SELECT 1 FROM UNNEST(cpc) c WHERE c.code LIKE 'C25D3/38%')
GROUP BY country_code
ORDER BY publications DESC;
```

## 题录收割 SQL（计数确认后再跑，结果导出 CSV 交回流水线）

```sql
SELECT publication_number, country_code, publication_date, filing_date, family_id,
       (SELECT t.text FROM UNNEST(title_localized) t WHERE t.language IN ('en','zh') LIMIT 1) AS title,
       (SELECT a.text FROM UNNEST(abstract_localized) a WHERE a.language IN ('en','zh') LIMIT 1) AS abstract,
       ARRAY_TO_STRING(ARRAY(SELECT c.code FROM UNNEST(cpc) c), ';') AS cpc_codes
FROM `patents-public-data.patents.publications`
WHERE publication_date >= 20000101
  AND country_code IN ('CN','US','WO','EP','JP','KR','TW')
  AND EXISTS (SELECT 1 FROM UNNEST(cpc) c
              WHERE c.code LIKE 'C25D3/38%' OR c.code LIKE 'C25D5/18%'
                 OR c.code LIKE 'C25D7/12%' OR c.code LIKE 'H01L21/288%')
LIMIT 20000;
```

导出：查询结果页 →「保存结果 → 本地 CSV」。把 CSV 放回仓库 `data/`（harvest 文件已在 .gitignore 中忽略，原始收割文件不直接入库，清洗后才合并）。

## 后续自动化

首跑通后，把同一查询做成每周增量（`publication_date > 上次水位`），
可由 GitHub Actions 定时跑（需把 GCP 服务账号密钥存入仓库 Secrets，属后续步骤，届时再配）。
