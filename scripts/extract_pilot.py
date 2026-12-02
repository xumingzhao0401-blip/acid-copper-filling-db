#!/usr/bin/env python3
"""Step-2 pilot: full-text extraction on a stratified sample of the
already-screened relevant records.

Route: fetch the Google Patents page (description text), feed it to
DeepSeek with the SCHEMA field list, get one row per example back.
Script-side numeric check: every extracted number must literally
appear in the source text, otherwise it is flagged in notes.
Output: data/extraction/pilot_extract.csv (same columns as records.csv).
"""
import csv
import html as htmlmod
import json
import os
import re
import sys
import urllib.request
import urllib.error
from collections import defaultdict

RELEVANT = "data/screening/relevant_all.csv"
OUT = "data/extraction/pilot_extract.csv"
API = "https://api.deepseek.com/chat/completions"
SAMPLE_PLAN = {"damascene": 6, "pcb_via": 6, "tsv": 5, "tgv": 2,
               "other": 3, "unknown": 2}

FIELDS = ["record_id", "source_type", "source_id", "source_locator",
          "assignee_or_first_author", "year", "evidence_quote",
          "cuso4_g_l", "h2so4_g_l", "cl_ppm",
          "suppressor_chem", "suppressor_conc", "suppressor_conc_unit",
          "accelerator_chem", "accelerator_conc", "accelerator_conc_unit",
          "leveler_chem", "leveler_conc", "leveler_conc_unit",
          "other_additives", "additive_form", "additive_identity_status",
          "temperature_c", "current_mode", "current_density_asd",
          "pulse_params", "plating_time_min", "agitation", "flow_or_rpm",
          "anode", "application", "substrate", "seed_layer", "feature_type",
          "feature_width_nm", "hole_diameter_um", "depth_um",
          "aspect_ratio", "fill_result", "fill_time_or_rate",
          "thickness_um", "uniformity", "roughness", "other_results",
          "missing_fields", "data_quality", "notes"]

SYSTEM = """你是专利数据抽取员。从给出的专利说明书全文中，抽取每一个实施例（Example/实施例）里与酸性硫酸铜电镀填充有关的实验记录，每个实施例输出一条JSON对象。

铁律：
1. 原文没写的字段填 null，绝不推测、绝不补常识。
2. evidence_quote 必须摘录支撑关键数值的原文原句（一句即可）。
3. 添加剂只写原文给出的化学身份或商品名/代号，原文没给化学结构的不要猜。
4. 浓度按原文数值记录，单位另填 *_conc_unit；硫酸铜浓度 cuso4_g_l 以五水盐计，原文以无水盐/Cu2+计的在 notes 注明原值。
5. 电流密度换算成 ASD (A/dm²) 填 current_density_asd（1 A/m²=0.01 ASD，1 mA/cm²=0.1 ASD），原值写进 notes。
6. 若正文数值与表格数值不一致，在 notes 里明确指出矛盾，两处都记下，不要自行取舍。
7. data_quality：实施例实测填 "A"。
8. application 填 damascene/tsv/tgv/pcb_via 之一；fill_result 填 void_free/void/seam/conformal/dog_bone/not_reported 之一。
9. missing_fields 列出本条缺失的关键字段（分号分隔）。

只输出JSON：{"records": [ {字段: 值, ...}, ... ]}，字段名用给定的英文名。没有实施例数据时输出 {"records": []}。"""


def pick_sample():
    by_app = defaultdict(list)
    with open(RELEVANT, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            by_app[r["application"]].append(r)
    picked = []
    for app, n in SAMPLE_PLAN.items():
        lst = sorted(by_app.get(app, []),
                     key=lambda r: (r["confidence"] != "high",
                                    r["publication_number"]))
        picked.extend(lst[:n])
    return picked


def fetch_description(pub):
    noid = pub.replace("-", "")
    url = f"https://patents.google.com/patent/{noid}/en"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"})
    with urllib.request.urlopen(req, timeout=40) as r:
        page = r.read().decode("utf-8", "replace")
    m = re.search(r'itemprop="description"(.*?)(?=itemprop="claims"|itemprop="legalEvents"|</article>)',
                  page, re.S)
    chunk = m.group(1) if m else page
    text = re.sub(r"<[^>]+>", " ", chunk)
    text = htmlmod.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:70000]


def extract(api_key, model, pub, text):
    user = f"专利号：{pub}\n说明书全文：\n{text}"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": 8000,
    }).encode()
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        resp = json.loads(r.read())
    return json.loads(resp["choices"][0]["message"]["content"]), resp.get("usage", {})


NUM_FIELDS = ["cuso4_g_l", "h2so4_g_l", "cl_ppm", "suppressor_conc",
              "accelerator_conc", "leveler_conc", "temperature_c",
              "current_density_asd", "plating_time_min", "feature_width_nm",
              "hole_diameter_um", "depth_um", "aspect_ratio", "thickness_um"]


def num_in_text(val, text):
    s = str(val)
    cands = {s}
    try:
        f = float(s)
        cands.add(str(int(f)) if f == int(f) else str(f))
        cands.add(s.replace(".", "．"))
    except ValueError:
        pass
    return any(c in text for c in cands)


def main():
    api_key = os.environ["DEEPSEEK_API_KEY"]
    models = [os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"), "deepseek-chat"]
    sample = pick_sample()
    print(f"sample: {len(sample)} patents")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tot_in = tot_out = 0
    n_records = 0
    check_fail = 0
    check_total = 0
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for item in sample:
            pub = item["publication_number"]
            try:
                text = fetch_description(pub)
            except Exception as e:
                print(f"{pub}: FETCH FAILED {e}")
                continue
            if len(text) < 500:
                print(f"{pub}: description too short ({len(text)} chars), skipped")
                continue
            result, usage = None, {}
            for m in models:
                try:
                    result, usage = extract(api_key, m, pub, text)
                    break
                except Exception as e:
                    print(f"{pub}: extract error with {m}: {e}")
                    continue
            if result is None:
                continue
            tot_in += usage.get("prompt_tokens", 0)
            tot_out += usage.get("completion_tokens", 0)
            recs = result.get("records", [])
            print(f"{pub}: {len(text)} chars -> {len(recs)} records")
            for i, rec in enumerate(recs, 1):
                row = {k: rec.get(k, "") for k in FIELDS}
                row["record_id"] = f"{pub.replace('-', '')}-E{i}"
                row["source_type"] = "patent"
                row["source_id"] = pub.replace("-", "")
                row["year"] = (item["pub_date"] or "")[:4]
                if not row["application"]:
                    row["application"] = item["application"]
                flags = []
                for nf in NUM_FIELDS:
                    v = row.get(nf)
                    if v not in ("", None):
                        check_total += 1
                        if not num_in_text(v, text):
                            check_fail += 1
                            flags.append(f"{nf}={v}")
                if flags:
                    row["notes"] = (str(row.get("notes") or "") +
                                    " ⚠数字回查未命中：" + ";".join(flags)).strip()
                w.writerow(row)
                n_records += 1
    print(f"records extracted: {n_records}")
    print(f"numeric check: {check_total - check_fail}/{check_total} hit in source text")
    print(f"tokens: prompt {tot_in}, completion {tot_out}, total {tot_in + tot_out}")


if __name__ == "__main__":
    main()
