#!/usr/bin/env python3
"""每周增量收割：查水位日之后的新公开题录，写 CSV 并推进水位。
凭证经 GOOGLE_APPLICATION_CREDENTIALS（Actions 中由 GCP_SA_KEY 注入）。"""
import csv, os, sys
from datetime import date
from google.cloud import bigquery

SQL = """
SELECT publication_number, country_code, publication_date, filing_date, family_id,
       (SELECT t.text FROM UNNEST(title_localized) t WHERE t.language IN ('en','zh') LIMIT 1) AS title,
       ARRAY_TO_STRING(ARRAY(SELECT c.code FROM UNNEST(cpc) c), ';') AS cpc_codes
FROM `patents-public-data.patents.publications`
WHERE publication_date > @wm AND publication_date <= @today
  AND country_code IN ('CN','US','WO','EP','JP','KR','TW')
  AND EXISTS (SELECT 1 FROM UNNEST(cpc) c
              WHERE c.code LIKE 'C25D3/38%' OR c.code LIKE 'C25D5/18%'
                 OR c.code LIKE 'C25D7/12%' OR c.code LIKE 'H01L21/288%')
"""
def main():
    wm = int(open('data/watermark.txt').read().strip().replace('-', ''))
    today_d = date.today()
    today = int(today_d.strftime('%Y%m%d'))
    client = bigquery.Client()
    job = client.query(SQL, job_config=bigquery.QueryJobConfig(query_parameters=[
        bigquery.ScalarQueryParameter('wm', 'INT64', wm),
        bigquery.ScalarQueryParameter('today', 'INT64', today)]))
    rows = list(job.result())
    os.makedirs('data/incremental', exist_ok=True)
    out = f'data/incremental/inc_{today_d.isoformat()}.csv'
    with open(out, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['publication_number','country_code','publication_date','filing_date','family_id','title','cpc_codes'])
        for r in rows: w.writerow([r.publication_number, r.country_code, r.publication_date, r.filing_date, r.family_id, r.title, r.cpc_codes])
    open('data/watermark.txt', 'w').write(today_d.isoformat() + '\n')
    print(f'rows={len(rows)} bytes_billed={job.total_bytes_billed} -> {out}')
if __name__ == '__main__':
    main()
