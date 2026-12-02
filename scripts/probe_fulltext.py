#!/usr/bin/env python3
"""Probe: does the BigQuery public dataset carry full text
(description_localized / claims_localized) for our relevant records?
Samples up to 2 high-confidence records per application group from
data/screening/relevant_all.csv and reports text availability/length.
"""
import csv
import os
from collections import defaultdict

PROJECT = "nimble-album-516507-u4"
SRC = "`patents-public-data.patents.publications`"


def sample_ids():
    path = "data/screening/relevant_all.csv"
    by_app = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["confidence"] == "high":
                by_app[r["application"]].append(
                    (r["publication_number"], r["pub_date"]))
    pairs = []
    for app, lst in sorted(by_app.items()):
        pairs.extend(lst[:2])
    return pairs


def main():
    from google.cloud import bigquery
    pairs = sample_ids()
    ids = [p[0] for p in pairs]
    dates = [int(p[1].replace("-", "")) for p in pairs if p[1]]
    print("probing", len(ids), "records:", ids, "with date pruning:", dates)
    client = bigquery.Client(project=PROJECT)
    q = f"""
    SELECT publication_number, family_id,
      ARRAY_LENGTH(description_localized) AS n_desc,
      (SELECT SUM(LENGTH(t.text)) FROM UNNEST(description_localized) t) AS desc_chars,
      (SELECT STRING_AGG(DISTINCT t.language) FROM UNNEST(description_localized) t) AS desc_lang,
      (SELECT COUNTIF(t.truncated) FROM UNNEST(description_localized) t) AS desc_trunc,
      ARRAY_LENGTH(claims_localized) AS n_claims,
      (SELECT SUM(LENGTH(t.text)) FROM UNNEST(claims_localized) t) AS claims_chars
    FROM {SRC}
    WHERE publication_number IN UNNEST(@ids)
      AND publication_date IN UNNEST(@dates)
    """
    cfg = bigquery.QueryJobConfig(query_parameters=[
        bigquery.ArrayQueryParameter("ids", "STRING", ids),
        bigquery.ArrayQueryParameter("dates", "INT64", dates)])
    found = set()
    for r in client.query(q, job_config=cfg).result():
        found.add(r.publication_number)
        print(f"{r.publication_number} family={r.family_id} "
              f"desc: parts={r.n_desc} chars={r.desc_chars} lang={r.desc_lang} trunc_parts={r.desc_trunc} | "
              f"claims: parts={r.n_claims} chars={r.claims_chars}")
    missing = [i for i in ids if i not in found]
    if missing:
        print("NOT FOUND in source table:", missing)


if __name__ == "__main__":
    main()
