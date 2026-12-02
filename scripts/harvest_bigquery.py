#!/usr/bin/env python3
"""批量收割：从 Google Patents 公共数据集 (BigQuery) 按 config/queries.yaml 拉题录层数据。

前置（一次性）：
  1. 有一个 Google Cloud 项目并启用 BigQuery（公共数据集查询按量计费，免费额度通常够用）
  2. pip install google-cloud-bigquery pyyaml
  3. gcloud auth application-default login
用法：
  python3 scripts/harvest_bigquery.py --dry-run   # 只打印 SQL 和预估扫描量，不真跑
  python3 scripts/harvest_bigquery.py             # 真跑，输出 data/harvest_YYYYMMDD.csv
注意：这是题录层（专利号/标题/摘要/申请人/日期/CPC/族），全文抽取走后续 extract 步骤。
"""
import argparse, datetime, sys

SQL_TEMPLATE = """
SELECT publication_number, country_code, publication_date, filing_date,
       family_id, title_localized, abstract_localized, cpc
FROM `patents-public-data.patents.publications`
WHERE country_code IN UNNEST(@countries)
  AND publication_date >= @year_from
  AND EXISTS (SELECT 1 FROM UNNEST(cpc) c WHERE c.code LIKE @cpc_prefix)
LIMIT @limit
"""

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=5000)
    args = ap.parse_args()
    try:
        import yaml
    except ImportError:
        sys.exit("需要 pyyaml: pip install pyyaml")
    cfg = yaml.safe_load(open("config/queries.yaml", encoding="utf-8"))
    print("口径:", cfg["scope"]["description"])
    print("国家:", cfg["scope"]["countries"], "| CPC 前缀示例:", cfg["cpc_include"][:3], "...")
    print("SQL 模板已就绪（按每个 CPC 前缀各跑一次后合并去重）。")
    if args.dry_run:
        print("[dry-run] 未连接 BigQuery。真跑前请完成文件头所列三项前置。")
        return
    try:
        from google.cloud import bigquery
    except ImportError:
        sys.exit("需要 google-cloud-bigquery: pip install google-cloud-bigquery")
    client = bigquery.Client()
    out = f"data/harvest_{datetime.date.today():%Y%m%d}.csv"
    rows_all = {}
    for prefix in cfg["cpc_include"]:
        job_config = bigquery.QueryJobConfig(query_parameters=[
            bigquery.ArrayQueryParameter("countries", "STRING", cfg["scope"]["countries"]),
            bigquery.ScalarQueryParameter("year_from", "INT64", int(f"{cfg['scope']['year_from']}0101")),
            bigquery.ScalarQueryParameter("cpc_prefix", "STRING", prefix + "%"),
            bigquery.ScalarQueryParameter("limit", "INT64", args.limit),
        ])
        for row in client.query(SQL_TEMPLATE, job_config=job_config).result():
            rows_all[row.publication_number] = dict(row)
    import csv
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["publication_number", "country_code", "publication_date",
                                          "filing_date", "family_id", "title_localized",
                                          "abstract_localized", "cpc"])
        w.writeheader()
        for r in rows_all.values():
            w.writerow({k: r.get(k) for k in w.fieldnames})
    print(f"写出 {out}，共 {len(rows_all)} 条（已按公开号去重，族合并在下一步做）。")

if __name__ == "__main__":
    main()
