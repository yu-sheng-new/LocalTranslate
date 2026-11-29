# -*- coding: utf-8 -*-
"""可选：把 中英对照 Excel 导成 terms.tsv（两列：英文 / 中文）"""
import sys, os, re, time
try:
    from openpyxl import load_workbook
except ImportError:
    print("需要 openpyxl: pip install openpyxl")
    sys.exit(1)

if len(sys.argv) < 2:
    print("用法: python import_terms.py <excel路径> [输出目录]")
    sys.exit(1)

SRC = sys.argv[1]
OUT = os.path.join(sys.argv[2] if len(sys.argv) > 2 else os.path.dirname(os.path.abspath(__file__)), "terms.tsv")

def norm(s):
    s = str(s or "").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return re.sub(r"\s+", " ", s).strip()

wb = load_workbook(SRC, data_only=True, read_only=True)
ws = wb.worksheets[0]
pairs = {}
for i, row in enumerate(ws.iter_rows(values_only=True)):
    if i == 0:
        continue
    if not row or len(row) < 2:
        continue
    en, zh = norm(row[0]), norm(row[1])
    if not en or not zh or en == zh:
        continue
    if en.lower() in pairs:
        continue
    pairs[en.lower()] = (en, zh)
wb.close()

with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    for k, (en, zh) in pairs.items():
        f.write(f"{en}\t{zh}\n")
print(f"导出 {len(pairs)} 条 -> {OUT}")