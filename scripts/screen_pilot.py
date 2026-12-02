#!/usr/bin/env python3
"""Pilot screening: random 100 records from the BigQuery harvest table,
classified by DeepSeek (title+abstract only, one call per record).

Output: data/screening/pilot_100.csv + usage summary on stdout.
Relevance definition: acidic copper electroplating for filling
(damascene / TSV / TGV / PCB microvia) or its additive chemistry
(suppressor / accelerator / leveler). Everything else is not relevant.
"""
import csv
import json
import os
import sys
import urllib.request
import urllib.error

PROJECT = "nimble-album-516507-u4"
TABLE = f"`{PROJECT}.harvest.raw_20261202`"
LIMIT = int(os.environ.get("PILOT_LIMIT", "100"))
OUT = os.environ.get("SCREEN_OUT", "data/screening/pilot_100.csv")
WORKERS = int(os.environ.get("SCREEN_WORKERS", "5"))
API = "https://api.deepseek.com/chat/completions"

SYSTEM = (
    "你是专利初筛员。只根据给出的标题和摘要判断，不要猜测摘要没写的内容。"
    "相关(relevant=true)的定义：酸性硫酸铜电镀用于孔/沟槽填充"
    "（大马士革、TSV、TGV、PCB微孔/盲孔），或其添加剂化学"
    "（抑制剂/加速剂/整平剂/光亮剂配方）。"
    "不相关：其他金属电镀、铜箔制造、电解精炼、蚀刻、电镀设备结构、"
    "与填充无关的表面处理。"
    '只输出JSON：{"relevant": true或false, '
    '"application": "damascene|tsv|tgv|pcb_via|other|unknown", '
    '"confidence": "high|low", "reason": "理由（中文25字内，引用摘要原词）"}'
)


def fetch_rows():
    from google.cloud import bigquery
    seen = set()
    exclude_path = "data/screening/screened_ids.txt"
    if os.path.exists(exclude_path):
        with open(exclude_path, encoding="utf-8") as f:
            seen = {ln.strip() for ln in f if ln.strip()}
    client = bigquery.Client(project=PROJECT)
    q = f"""
    SELECT publication_number, country_code,
           CAST(publication_date AS STRING) AS pub_date,
           title, abstract
    FROM {TABLE}
    ORDER BY RAND()
    LIMIT {LIMIT * 4}
    """
    rows = []
    for r in client.query(q).result():
        d = dict(r)
        if d["publication_number"] in seen:
            continue
        pd = str(d.get("pub_date") or "")
        if len(pd) == 8 and pd.isdigit():
            d["pub_date"] = f"{pd[:4]}-{pd[4:6]}-{pd[6:]}"
        rows.append(d)
        if len(rows) >= LIMIT:
            break
    print(f"excluded {len(seen)} already-screened ids; kept {len(rows)} new rows")
    return rows


def classify(api_key, model, title, abstract):
    user = f"标题：{title}\n摘要：{(abstract or '')[:1200]}"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": 500,
    }).encode()
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        resp = json.loads(r.read())
    content = resp["choices"][0]["message"]["content"]
    try:
        return json.loads(content), resp.get("usage", {})
    except json.JSONDecodeError:
        import re
        m = re.search(r'"relevant"\s*:\s*(true|false)', content)
        if not m:
            raise
        return {"relevant": m.group(1) == "true", "application": "unknown",
                "confidence": "low", "reason": "(JSON截断，靠正则兜底)"}, resp.get("usage", {})


def main():
    api_key = os.environ["DEEPSEEK_API_KEY"]
    models = [os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"), "deepseek-chat"]
    rows = fetch_rows()
    print(f"fetched {len(rows)} rows")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)

    def judge(row):
        for m in models:
            try:
                verdict, usage = classify(api_key, m, row["title"], row["abstract"])
                return verdict, usage
            except urllib.error.HTTPError as e:
                if e.code in (400, 404) and m != models[-1]:
                    continue
                raise
            except Exception:
                if m == models[-1]:
                    return ({"relevant": "", "application": "",
                             "confidence": "", "reason": "(调用失败，待重跑)"}, {})
                continue

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        results = list(ex.map(judge, rows))
    tot_in = sum(u.get("prompt_tokens", 0) for _, u in results)
    tot_out = sum(u.get("completion_tokens", 0) for _, u in results)
    n_rel = 0
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["publication_number", "country", "pub_date", "title",
                    "relevant", "application", "confidence", "reason"])
        for row, (verdict, usage) in zip(rows, results):
            raw_rel = verdict.get("relevant")
            rel = raw_rel if isinstance(raw_rel, bool) else ""
            if rel is True:
                n_rel += 1
            w.writerow([row["publication_number"], row["country_code"],
                        row["pub_date"], row["title"], rel,
                        verdict.get("application", ""),
                        verdict.get("confidence", ""),
                        verdict.get("reason", "")])
    print(f"relevant: {n_rel}/{len(rows)}")
    print(f"tokens: prompt {tot_in}, completion {tot_out}, total {tot_in+tot_out}")
    if len(rows):
        print(f"per-record avg tokens: {(tot_in+tot_out)/len(rows):.0f}")


if __name__ == "__main__":
    main()
