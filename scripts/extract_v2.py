#!/usr/bin/env python3
"""Step-2 extraction v2.

Fixes over v1:
1. Per-example chunking: description split at example markers, each
   chunk gets its own call with the shared preamble prepended.
2. Raw-then-convert: model reports RAW values with given basis;
   the SCRIPT converts to standard units deterministically and
   appends conversion provenance to notes.
3. Chem-identity retry when concentrations exist but identities empty.
4. Same-stem dedup in sampling (A/B/C republications).
Output: data/extraction/pilot_extract_v2.csv (records.csv columns).
"""
import csv
import html as htmlmod
import json
import os
import re
import urllib.request
import urllib.error
from collections import defaultdict

RELEVANT = "data/screening/relevant_all.csv"
OUT = "data/extraction/pilot_extract_v2.csv"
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

SYSTEM = """你是专利数据抽取员。下面给你一段专利说明书文字：先是全篇共用的镀液/工艺说明，然后是某一个实施例（或对比例）的段落。抽取该实施例的酸性硫酸铜电镀填充实验记录；若段落里有多个变体（如表格列出多个配方），每个变体输出一条。

铁律：
1. 原文没写的填 null，绝不推测。定量优先：原文有数字必须抽数字，不许用定性词代替数字。
2. evidence_quote 摘录支撑关键数值的原文原句。
3. 添加剂化学身份只写原文给出的名称/结构/商品名/代号，不猜；只知商品名时 additive_identity_status 填 trade_name_only，能确定化学身份填 chemical_known，都不知道填 unknown。
4. 关键量必须同时给出原值与口径（不要自己换算，换算由程序做）：
   - cuso4_value（数字）, cuso4_given_as ∈ pentahydrate（五水硫酸铜）/anhydrous（无水硫酸铜）/cu（以Cu计）/mol（mol/L）/unknown
   - h2so4_value, h2so4_given_as ∈ gL（g/L）/mL_conc（浓硫酸 mL/L）/mol/unknown
   - cl_value, cl_given_as ∈ ppm（ppm或mg/L）/gL/hcl_ml（盐酸 mL/L）/unknown
   - current_value, current_given_as ∈ asd（A/dm²）/A_m2/mA_cm2/A_cm2/unknown；脉冲正反向分别记入 pulse_params 并在 current_value 填正向值
5. 三剂浓度填 *_conc + *_conc_unit（原文单位照填）；几何尺寸（孔径/孔深/线宽）与结果数值（填充率%、厚度、时间、粗糙度）务必抽全；深宽比原文没给但孔径孔深都有时 aspect_ratio 留 null（程序计算）。
6. 正文与表格数值不一致时 notes 注明矛盾、两处都记。
7. 对比例在 notes 开头标「对比例」。data_quality 实施例实测填 "A"。
8. application ∈ damascene/tsv/tgv/pcb_via；fill_result ∈ void_free/void/seam/conformal/dog_bone/not_reported。
9. missing_fields 列缺失关键字段（分号分隔）。
10. 功能归属只认原文标注：原文明确称某物质为抑制剂/加速剂/整平剂（或英文 suppressor/accelerator/leveler）时才填对应 *_chem/*_conc。原文只给出物质名称、未标注功能的，一律写入 other_additives，格式「名称@浓度 单位」多条以分号分隔。严禁凭化学常识推断功能——例如见到 SPS 不得自动填入 accelerator_chem，见到 PEG 不得自动填入 suppressor_chem；功能推断是后续独立步骤，不在本环节做。

只输出JSON：{"records":[{...}]}，字段名用SCHEMA英文名加上述四个*_value/*_given_as辅助字段。无实验数据输出 {"records":[]}。"""

RETRY_SYSTEM = """只做一件事：从这段专利文字中找添加剂信息。纪律：功能归属只认原文标注——原文明确称其为抑制剂/加速剂/整平剂的才填对应字段；原文只给名称未标功能的，写入 unlabeled_additives（格式「名称@浓度 单位」分号分隔），严禁凭化学常识推断功能。另找氯离子含量（cl_value 数字 + cl_given_as ∈ ppm/gL/hcl_ml/unknown，没写填 null）。
只输出JSON：{"suppressor_chem":..., "accelerator_chem":..., "leveler_chem":..., "unlabeled_additives":..., "cl_value":..., "cl_given_as":..., "additive_identity_status": "chemical_known/trade_name_only/unknown"}"""


def stem(pub):
    return re.sub(r"-[A-Z]\d?$", "", pub)


def pick_sample():
    by_app = defaultdict(list)
    with open(RELEVANT, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            by_app[r["application"]].append(r)
    picked, used_stems = [], set()
    for app, n in SAMPLE_PLAN.items():
        lst = sorted(by_app.get(app, []),
                     key=lambda r: (r["confidence"] != "high",
                                    r["publication_number"]))
        cnt = 0
        for r in lst:
            if cnt >= n:
                break
            if stem(r["publication_number"]) in used_stems:
                continue
            used_stems.add(stem(r["publication_number"]))
            picked.append(r)
            cnt += 1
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
    return re.sub(r"\s+", " ", text).strip()


MARKER = re.compile(r"(实施例\s*\d+|实施例[一二三四五六七八九十]+|对比例\s*\d+|"
                    r"Example\s*\d+|EXAMPLE\s*\d+|Comparative Example\s*\d+)")


def split_examples(text):
    parts = MARKER.split(text)
    preamble = parts[0][-5000:]
    chunks = []
    for i in range(1, len(parts) - 1, 2):
        chunks.append((parts[i], (parts[i] + " " + parts[i + 1])[:12000]))
    if not chunks:
        chunks = [("全文", text[:30000])]
    return preamble, chunks


def call_llm(api_key, models, system, user, max_tokens=4000):
    last = None
    for m in models:
        body = json.dumps({
            "model": m,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
            "temperature": 0, "max_tokens": max_tokens}).encode()
        req = urllib.request.Request(API, data=body, method="POST", headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                resp = json.loads(r.read())
            return json.loads(resp["choices"][0]["message"]["content"]), resp.get("usage", {})
        except Exception as e:
            last = e
            continue
    raise last


MW_CU, MW_ANH, MW_PENTA, MW_H2SO4 = 63.546, 159.609, 249.685, 98.079


def sig(x):
    return float(f"{x:.4g}")


def convert(row, notes):
    """Fill standardized fields from raw *_value/*_given_as; log provenance."""
    v, basis = row.pop("cuso4_value", None), row.pop("cuso4_given_as", None)
    if v not in (None, "", "null"):
        try:
            x = float(v)
            if basis == "pentahydrate":
                row["cuso4_g_l"] = sig(x)
            elif basis == "anhydrous":
                row["cuso4_g_l"] = sig(x * MW_PENTA / MW_ANH)
                notes.append(f"换算：cuso4_g_l={row['cuso4_g_l']} ← 原文 {v} g/L 无水硫酸铜 ×{MW_PENTA/MW_ANH:.3f}")
            elif basis == "cu":
                row["cuso4_g_l"] = sig(x * MW_PENTA / MW_CU)
                notes.append(f"换算：cuso4_g_l={row['cuso4_g_l']} ← 原文 {v} g/L 以Cu计 ×{MW_PENTA/MW_CU:.3f}")
            elif basis == "mol":
                row["cuso4_g_l"] = sig(x * MW_PENTA)
                notes.append(f"换算：cuso4_g_l={row['cuso4_g_l']} ← 原文 {v} mol/L ×{MW_PENTA}")
            else:
                row["cuso4_g_l"] = sig(x)
                notes.append(f"cuso4 口径未明，原值 {v} 暂按五水盐记")
        except (TypeError, ValueError):
            pass
    v, basis = row.pop("h2so4_value", None), row.pop("h2so4_given_as", None)
    if v not in (None, "", "null"):
        try:
            x = float(v)
            if basis == "gL":
                row["h2so4_g_l"] = sig(x)
            elif basis == "mL_conc":
                row["h2so4_g_l"] = sig(x * 1.84 * 0.98)
                notes.append(f"换算：h2so4_g_l={row['h2so4_g_l']} ← 原文 {v} mL/L 浓硫酸 ×1.803（密度1.84×98%）")
            elif basis == "mol":
                row["h2so4_g_l"] = sig(x * MW_H2SO4)
                notes.append(f"换算：h2so4_g_l={row['h2so4_g_l']} ← 原文 {v} mol/L ×{MW_H2SO4}")
            else:
                row["h2so4_g_l"] = sig(x)
                notes.append(f"h2so4 口径未明，原值 {v} 暂按 g/L 记")
        except (TypeError, ValueError):
            pass
    v, basis = row.pop("cl_value", None), row.pop("cl_given_as", None)
    if v not in (None, "", "null"):
        try:
            x = float(v)
            if basis == "ppm":
                row["cl_ppm"] = sig(x)
            elif basis == "gL":
                row["cl_ppm"] = sig(x * 1000)
                notes.append(f"换算：cl_ppm={row['cl_ppm']} ← 原文 {v} g/L ×1000")
            elif basis == "hcl_ml":
                row["cl_ppm"] = sig(x * 428.3)
                notes.append(f"换算：cl_ppm={row['cl_ppm']} ← 原文 {v} mL/L 37%盐酸 ×428.3")
            else:
                row["cl_ppm"] = sig(x)
                notes.append(f"cl 口径未明，原值 {v} 暂按 ppm 记")
        except (TypeError, ValueError):
            pass
    v, basis = row.pop("current_value", None), row.pop("current_given_as", None)
    if v not in (None, "", "null"):
        try:
            x = float(v)
            if basis == "asd":
                row["current_density_asd"] = sig(x)
            elif basis == "A_m2":
                row["current_density_asd"] = sig(x * 0.01)
                notes.append(f"换算：current_density_asd={row['current_density_asd']} ← 原文 {v} A/m² ×0.01")
            elif basis == "mA_cm2":
                row["current_density_asd"] = sig(x * 0.1)
                notes.append(f"换算：current_density_asd={row['current_density_asd']} ← 原文 {v} mA/cm² ×0.1")
            elif basis == "A_cm2":
                row["current_density_asd"] = sig(x * 100)
                notes.append(f"换算：current_density_asd={row['current_density_asd']} ← 原文 {v} A/cm² ×100")
            else:
                row["current_density_asd"] = sig(x)
                notes.append(f"电流密度口径未明，原值 {v} 暂按 ASD 记")
        except (TypeError, ValueError):
            pass
    if not row.get("aspect_ratio"):
        try:
            d = float(row.get("depth_um"))
            dia = float(row.get("hole_diameter_um"))
            if d > 0 and dia > 0:
                row["aspect_ratio"] = sig(d / dia)
                notes.append(f"计算：aspect_ratio={row['aspect_ratio']} ← depth {d}/diameter {dia}（calc）")
        except (TypeError, ValueError):
            pass


RAW_NUM_FIELDS = ["cuso4_value", "h2so4_value", "cl_value", "current_value",
                  "suppressor_conc", "accelerator_conc", "leveler_conc",
                  "temperature_c", "plating_time_min", "feature_width_nm",
                  "hole_diameter_um", "depth_um", "thickness_um"]


def num_in_text(val, text):
    s = str(val)
    cands = {s}
    try:
        f = float(s)
        cands.add(str(int(f)) if f == int(f) else str(f))
    except (TypeError, ValueError):
        pass
    return any(c in text for c in cands)


HELPERS = ["cuso4_value", "cuso4_given_as", "h2so4_value", "h2so4_given_as",
           "cl_value", "cl_given_as", "current_value", "current_given_as"]


def main():
    api_key = os.environ["DEEPSEEK_API_KEY"]
    models = [os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"), "deepseek-chat"]
    sample = pick_sample()
    print(f"sample: {len(sample)} patents (stem-deduped)")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tot_in = tot_out = 0
    n_records = 0
    check_fail = check_total = 0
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
                print(f"{pub}: too short, skipped")
                continue
            preamble, chunks = split_examples(text)
            got = 0
            for marker, chunk in chunks:
                user = (f"专利号：{pub}\n【共用说明】\n{preamble}\n"
                        f"【本段：{marker}】\n{chunk}")
                try:
                    result, usage = call_llm(api_key, models, SYSTEM, user)
                except Exception as e:
                    print(f"{pub} {marker}: extract error {e}")
                    continue
                tot_in += usage.get("prompt_tokens", 0)
                tot_out += usage.get("completion_tokens", 0)
                for rec in result.get("records", []):
                    row = {k: rec.get(k, "") for k in FIELDS}
                    for hf in HELPERS:
                        row[hf] = rec.get(hf)
                    notes = []
                    if row.get("notes"):
                        notes.append(str(row["notes"]))
                    chem_empty = not any([row.get("suppressor_chem"),
                                          row.get("accelerator_chem"),
                                          row.get("leveler_chem")])
                    has_conc = any([row.get("suppressor_conc"),
                                    row.get("accelerator_conc"),
                                    row.get("leveler_conc")])
                    if chem_empty and has_conc:
                        try:
                            r2, u2 = call_llm(api_key, models, RETRY_SYSTEM,
                                              f"专利号：{pub}\n{preamble}\n{chunk}",
                                              max_tokens=800)
                            tot_in += u2.get("prompt_tokens", 0)
                            tot_out += u2.get("completion_tokens", 0)
                            for cf in ["suppressor_chem", "accelerator_chem", "leveler_chem"]:
                                if r2.get(cf):
                                    row[cf] = r2[cf]
                            if r2.get("cl_value") not in (None, "", "null"):
                                row["cl_value"] = r2["cl_value"]
                                row["cl_given_as"] = r2.get("cl_given_as")
                            if r2.get("unlabeled_additives"):
                                prev = str(row.get("other_additives") or "")
                                row["other_additives"] = (prev + ";" if prev else "") + str(r2["unlabeled_additives"])
                            if r2.get("additive_identity_status") and not row.get("additive_identity_status"):
                                row["additive_identity_status"] = r2["additive_identity_status"]
                        except Exception:
                            pass
                    flags = []
                    for nf in RAW_NUM_FIELDS:
                        v = rec.get(nf)
                        if v not in ("", None, "null"):
                            check_total += 1
                            if not num_in_text(v, preamble + chunk):
                                check_fail += 1
                                flags.append(f"{nf}={v}")
                    if flags:
                        notes.append("⚠原值回查未命中：" + ";".join(flags))
                    convert(row, notes)
                    for hf in HELPERS:
                        row.pop(hf, None)
                    n_records += 1
                    got += 1
                    row["record_id"] = f"{pub.replace('-', '')}-E{got}"
                    row["source_type"] = "patent"
                    row["source_id"] = pub.replace("-", "")
                    row["year"] = (item["pub_date"] or "")[:4]
                    if not row.get("application"):
                        row["application"] = item["application"]
                    if not row.get("source_locator"):
                        row["source_locator"] = marker
                    row["notes"] = " ".join(notes)
                    w.writerow(row)
            print(f"{pub}: {len(chunks)} chunks -> {got} records")
    print(f"records extracted: {n_records}")
    print(f"raw numeric check: {check_total - check_fail}/{check_total} hit")
    print(f"tokens: prompt {tot_in}, completion {tot_out}, total {tot_in + tot_out}")


if __name__ == "__main__":
    main()
