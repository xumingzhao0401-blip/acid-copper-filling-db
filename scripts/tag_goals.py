"""Goal-tagging layer v1 (interpretation layer; never touches records.csv).
Record-level 'measured' tags derive deterministically from records.csv fields.
Patent-level = union of record tags + title hints (flagged separately)."""
import csv, re, unicodedata
from collections import Counter, defaultdict

def norm(s): return unicodedata.normalize("NFKC", s or "").lower()

KW = {
 "roughness_flatness": ["roughness", "粗糙", "平整", "平滑", "光泽", "光亮", "镜面", "表面粗", "平坦", "ra ", "rz ", "gloss", "mirror-like", "smooth surface"],
 "cmp_dishing": ["dishing", "cmp", "凹陷", "碟形", "抛光", "研磨後", "erosion", "侵蚀", "over-polish"],
 "elongation": ["elongation", "延展", "伸长率", "伸長", "ductil", "韧性", "彎曲", "弯曲性", "flexib"],
 "stress": ["stress", "应力", "應力", "翘曲", "warpage", "低應力", "internal stress"],
 "grain_structure": ["grain", "晶粒", "结晶", "crystal", "孪晶", "孿晶", "twin", "双晶", "雙晶", "结晶粒", "晶粒尺寸", "晶粒径", "texture", "取向"],
 "bonding_adhesion": ["bonding", "键合", "鍵合", "adhesion", "附着", "附著", "peel", "接合强度", "接合強度", "bond strength"],
 "uniformity": ["uniformity", "均匀", "均勻", "均一性", "膜厚分布", "thickness distribution", "throwing power", "均鍍"],
 "resistivity": ["resistivity", "电阻率", "電阻率", "导电率", "導電", "electrical resistance"],
 "hardness_strength": ["hardness", "硬度", "维氏", "維氏", "vickers", "tensile", "拉伸", "强度", "強度", "抗拉"],
 "purity": ["purity", "纯度", "純度", "impurity", "杂质", "雜質", "碳含量", "sulfur content", "不纯物", "不純物"],
 "reliability": ["corrosion", "腐蚀", "腐蝕", "reliability", "可靠", "electromigration", "电迁移", "電遷移", "whisker", "晶须", "晶鬚"],
}
FILL_OUTCOMES = {"void_free", "void", "seam", "dog_bone"}

rows = list(csv.DictReader(open("/tmp/records_now.csv", encoding="utf-8")))
rec_tags = {}
for r in rows:
    tags = set()
    fr = r["fill_result"]
    if fr in FILL_OUTCOMES: tags.add("filling")
    if fr == "conformal": tags.add("conformal")
    if r["roughness"].strip(): tags.add("roughness_flatness")
    if r["uniformity"].strip(): tags.add("uniformity")
    text = norm(r["other_results"] + " " + r["uniformity"] + " " + r["roughness"])
    for g, kws in KW.items():
        if any(k in text for k in kws): tags.add(g)
    rec_tags[r["record_id"]] = tags

with open("/home/hatch/workspace/goal_tags/goal_tags_records.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["record_id", "source_id", "goals_measured"])
    for r in rows: w.writerow([r["record_id"], r["source_id"], ";".join(sorted(rec_tags[r["record_id"]]))])

by_pat = defaultdict(set); pat_rows = Counter()
for r in rows:
    by_pat[r["source_id"]] |= rec_tags[r["record_id"]]; pat_rows[r["source_id"]] += 1
titles = {}
try:
    for r in csv.DictReader(open("/tmp/relevant_all_merged.csv", encoding="utf-8")):
        titles[r["publication_number"].replace("-", "")] = r["title"]
except FileNotFoundError:
    pass
with open("/home/hatch/workspace/goal_tags/goal_tags_patents.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["source_id", "n_records", "goals_measured", "title_hint_goals_not_measured"])
    for p in sorted(by_pat):
        hint = set()
        t = norm(titles.get(p, ""))
        for g, kws in KW.items():
            if any(k in t for k in kws): hint.add(g)
        if "fill" in t or "filling" in t: hint.add("filling")
        w.writerow([p, pat_rows[p], ";".join(sorted(by_pat[p])), ";".join(sorted(hint - by_pat[p]))])

print("=== 记录级标注 ===")
c = Counter()
for t in rec_tags.values(): c.update(t)
for g, n in c.most_common(): print(g, n)
print("无任何目标标注的记录:", sum(1 for t in rec_tags.values() if not t))
print("\n=== 专利级标注 (399 篇) ===")
pc = Counter()
for p, t in by_pat.items(): pc.update(t)
for g, n in pc.most_common(): print(g, n)
print("专利完全无标注:", sum(1 for t in by_pat.values() if not t))
print("只测填充、没测其他任何目标的专利:", sum(1 for t in by_pat.values() if t == {"filling"}))
print("有目标但完全不测填充的专利:", sum(1 for t in by_pat.values() if t and "filling" not in t and "conformal" not in t))
print("\n=== 经典商品名 (trade_name_only 记录里的化学身份原文 Top) ===")
tn = Counter()
for r in rows:
    if r["additive_identity_status"] == "trade_name_only":
        for k in ["suppressor_chem", "accelerator_chem", "leveler_chem"]:
            if r[k].strip(): tn[r[k].strip()] += 1
for name, n in tn.most_common(12): print(n, name)
