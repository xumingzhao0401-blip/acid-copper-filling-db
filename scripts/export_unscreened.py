#!/usr/bin/env python3
"""Export all UNSCREENED harvest records as chunk files for external
screening (e.g. by another Muse session).

Reads the definitive exclusion list data/screening/screened_ids.txt,
pulls the full harvest table from BigQuery, drops screened ids, and
writes deterministic chunks of 250 records (sorted by
publication_number) to data/screening/unscreened/chunk_NNN.csv plus a
manifest.csv. Abstracts truncated to 800 chars (screening judges from
title + abstract head, same as the DeepSeek pass which saw 1200).
"""
import csv
import os

PROJECT = "nimble-album-516507-u4"
TABLE = f"`{PROJECT}.harvest.raw_20261202`"
OUTDIR = "data/screening/unscreened"
CHUNK = 250


def main():
    from google.cloud import bigquery
    seen = set()
    with open("data/screening/screened_ids.txt", encoding="utf-8") as f:
        seen = {ln.strip() for ln in f if ln.strip()}
    print(f"exclusion list: {len(seen)} ids")
    client = bigquery.Client(project=PROJECT)
    q = f"""
    SELECT publication_number, country_code,
           CAST(publication_date AS STRING) AS pub_date, title, abstract
    FROM {TABLE}
    ORDER BY publication_number
    """
    rows = []
    total = 0
    for r in client.query(q).result():
        total += 1
        d = dict(r)
        if d["publication_number"] in seen:
            continue
        pd = str(d.get("pub_date") or "")
        if len(pd) == 8 and pd.isdigit():
            d["pub_date"] = f"{pd[:4]}-{pd[4:6]}-{pd[6:]}"
        rows.append(d)
    print(f"harvest total: {total}; unscreened exported: {len(rows)}")
    os.makedirs(OUTDIR, exist_ok=True)
    manifest = []
    for i in range(0, len(rows), CHUNK):
        part = rows[i:i + CHUNK]
        name = f"chunk_{i // CHUNK + 1:03d}.csv"
        with open(os.path.join(OUTDIR, name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["publication_number", "country_code", "pub_date", "title", "abstract"])
            for d in part:
                w.writerow([d["publication_number"], d["country_code"], d["pub_date"],
                            (d["title"] or "").replace("\n", " ").strip(),
                            (d["abstract"] or "").replace("\n", " ").strip()[:800]])
        manifest.append([name, len(part), part[0]["publication_number"], part[-1]["publication_number"]])
    with open(os.path.join(OUTDIR, "manifest.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["chunk_file", "n_records", "first_id", "last_id"])
        w.writerows(manifest)
    print(f"chunks written: {len(manifest)}")


if __name__ == "__main__":
    main()
