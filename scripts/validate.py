#!/usr/bin/env python3
"""入库质检：校验 data/records.csv 是否符合 SCHEMA.md v0.1。
用法: python3 scripts/validate.py [data/records.csv]
只查结构与量纲合理性，不判断科学对错。退出码 0=通过, 1=有错误。"""
import csv, sys

REQUIRED = ["record_id", "source_type", "source_id", "source_locator", "year",
            "additive_form", "application", "data_quality"]
ENUMS = {
    "source_type": {"paper", "patent", "thesis"},
    "additive_form": {"working_bath", "concentrate_recipe"},
    "additive_identity_status": {"chemical_known", "trade_name_only", "unknown"},
    "application": {"damascene", "tsv", "tgv", "pcb_via"},
    "current_mode": {"DC", "pulse", "pulse_reverse", "periodic_reverse"},
    "fill_result": {"void_free", "void", "seam", "conformal", "dog_bone", "not_reported"},
    "data_quality": {"A", "B", "C"},
}
# 物理合理范围（超出只警告，可能是真极端工艺，也可能是单位换算错）
RANGES = {
    "cuso4_g_l": (0, 400), "h2so4_g_l": (0, 300), "cl_ppm": (0, 1000),
    "temperature_c": (0, 90), "current_density_asd": (0, 100),
    "aspect_ratio": (0, 100), "hole_diameter_um": (0, 2000), "depth_um": (0, 5000),
}

def main(path="data/records.csv"):
    errors, warnings = [], []
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    seen = set()
    for i, r in enumerate(rows, start=2):
        rid = r.get("record_id", f"line{i}")
        if rid in seen:
            errors.append(f"{rid}: record_id 重复")
        seen.add(rid)
        for col in REQUIRED:
            if not r.get(col, "").strip():
                errors.append(f"{rid}: 必填字段 {col} 为空")
        for col, allowed in ENUMS.items():
            v = r.get(col, "").strip()
            if v and v not in allowed:
                errors.append(f"{rid}: {col}={v!r} 不在允许值 {sorted(allowed)}")
        for col, (lo, hi) in RANGES.items():
            v = r.get(col, "").strip()
            if not v:
                continue
            try:
                x = float(v)
            except ValueError:
                errors.append(f"{rid}: {col}={v!r} 不是数字")
                continue
            if not (lo <= x <= hi):
                warnings.append(f"{rid}: {col}={x} 超出常见范围 [{lo},{hi}]，核查单位换算")
        if r.get("data_quality") == "C":
            warnings.append(f"{rid}: data_quality=C（二手汇编未回原文），不得用于定量结论")
    for w in warnings:
        print("WARN:", w)
    for e in errors:
        print("ERROR:", e)
    print(f"共 {len(rows)} 行，错误 {len(errors)}，警告 {len(warnings)}")
    return 1 if errors else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "data/records.csv"))
