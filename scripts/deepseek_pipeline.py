#!/usr/bin/env python3
"""DeepSeek 初筛 + 抽取（OpenAI 兼容接口）。
环境变量：DEEPSEEK_API_KEY（本项目专用 Key，勿与其他服务共用）、
          DEEPSEEK_MODEL_FAST（初筛，默认 deepseek-chat）、
          DEEPSEEK_MODEL_EXTRACT（抽取，默认 deepseek-chat）
用法：
  python3 scripts/deepseek_pipeline.py classify harvest.csv   # 题录 -> 相关性分数 CSV
  python3 scripts/deepseek_pipeline.py extract  patent.txt    # 全文文本 -> 按 SCHEMA 的 JSON
防幻觉三条（写死在提示词里）：
  1. 原文没写的字段返回 null，不许推测；
  2. 每个数值字段必须附 evidence（原文原句）；
  3. 数值必须与原文字符串一致，单位换算由 validate/人工环节做，不让模型心算。
"""
import json, os, sys

CLASSIFY_PROMPT = """你是电镀文献初筛员。判断这条专利是否属于「酸性硫酸盐镀铜填充」范畴\
（大马士革/TSV/TGV/PCB微孔填充，或酸铜添加剂三组分体系）。\
只输出 JSON：{"relevant": true/false, "score": 0-100, "application": "damascene|tsv|tgv|pcb_via|other", "reason": "一句话"}。
标题：{title}
摘要：{abstract}"""

EXTRACT_PROMPT = """你是电镀数据抽取员。按字段表从专利实施例中抽取一条记录，只输出 JSON。
字段：cuso4_g_l, h2so4_g_l, cl_ppm, suppressor_chem, suppressor_conc, suppressor_conc_unit,
accelerator_chem, accelerator_conc, accelerator_conc_unit, leveler_chem, leveler_conc, leveler_conc_unit,
additive_form(working_bath|concentrate_recipe), temperature_c, current_mode(DC|pulse|pulse_reverse),
current_density_asd, plating_time_min, application(damascene|tsv|tgv|pcb_via),
hole_diameter_um, depth_um, aspect_ratio, fill_result(void_free|void|seam|conformal|dog_bone|not_reported)。
规则：原文没写的返回 null；禁止推测和单位换算（按原文数值填，单位原文不同时在 notes 写明原值）；
每个非空数值另在 evidence 对象里给出原文原句。添加剂只写代号/商品名而成分未公开的，照填原文名并把 additive_identity_status 设为 trade_name_only。
专利文本：
{text}"""

def call_deepseek(prompt, model_env, default="deepseek-chat"):
    from openai import OpenAI
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        sys.exit("未设置 DEEPSEEK_API_KEY（请用本项目专用 Key，经环境变量注入，不要写进代码或仓库）")
    client = OpenAI(api_key=key, base_url="https://api.deepseek.com/v1")
    resp = client.chat.completions.create(
        model=os.environ.get(model_env, default),
        messages=[{"role": "user", "content": prompt}],
        temperature=0, response_format={"type": "json_object"})
    return json.loads(resp.choices[0].message.content)

def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "classify":
        import csv
        rows = list(csv.DictReader(open(path, encoding="utf-8")))
        for r in rows:
            out = call_deepseek(CLASSIFY_PROMPT.format(
                title=r.get("title_localized", ""), abstract=r.get("abstract_localized", "")),
                "DEEPSEEK_MODEL_FAST")
            print(r.get("publication_number"), json.dumps(out, ensure_ascii=False))
    elif cmd == "extract":
        text = open(path, encoding="utf-8").read()
        out = call_deepseek(EXTRACT_PROMPT.format(text=text[:60000]), "DEEPSEEK_MODEL_EXTRACT")
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        sys.exit(f"未知子命令 {cmd}")

if __name__ == "__main__":
    main()
