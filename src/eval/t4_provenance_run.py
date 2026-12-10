#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t4_provenance_run.py — Batch 8.5 任务 4 驱动：
1) 重跑修正后 provenance_stats（分母=冻结 Test-233 非空段，引文可定位率）→ T4_PROVENANCE.json
2) 运行 elg_edge_provenance（175 边精确溯源，重放 build_sselg 管线）
3) 把边级溯源写入 elg_quality_audit.xlsx 新表「事理边溯源175」→ T4_EDGES_DONE
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
B85 = ROOT / "outputs" / "b8_5"
ELG = ROOT / "outputs" / "elg"


def step1():
    print("== [T4-1] 修正后双层溯源统计 ==", flush=True)
    r = subprocess.run(
        [sys.executable, str(ROOT / "src/eval/provenance_stats.py")],
        cwd=ROOT, capture_output=True, text=True)
    print(r.stdout[-2000:], flush=True)
    if r.returncode != 0:
        print(r.stderr[-2000:], flush=True)
        raise SystemExit(1)
    stats = json.loads((B85 / "provenance_stats.json").read_text(encoding="utf-8"))
    (B85 / "T4_PROVENANCE.json").write_text(
        json.dumps({"script": "src/eval/provenance_stats.py（Batch 8.5 修正版）",
                    **stats}, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats


def step2():
    print("== [T4-2] 边级精确溯源（重放构建管线）==", flush=True)
    r = subprocess.run(
        [sys.executable, str(ROOT / "src/elg/elg_edge_provenance.py")],
        cwd=ROOT, capture_output=True, text=True)
    tail = r.stdout[-2500:]
    print(tail, flush=True)
    if r.returncode != 0:
        print(r.stderr[-3000:], flush=True)
        raise SystemExit(1)
    summ = json.loads((ELG / "ss_elg_v1_edge_provenance_summary.json").read_text(encoding="utf-8"))
    return summ


def step3():
    print("== [T4-3] 更新 elg_quality_audit.xlsx ==", flush=True)
    from openpyxl import load_workbook, Workbook
    from openpyxl.styles import Font
    recs = json.loads((ELG / "ss_elg_v1_edge_provenance.json").read_text(encoding="utf-8"))
    p = ELG / "elg_quality_audit.xlsx"
    wb = load_workbook(p) if p.exists() else Workbook()
    if "事理边溯源175" in wb.sheetnames:
        del wb["事理边溯源175"]
    ws = wb.create_sheet("事理边溯源175")
    hdr = ["源节点", "目标节点", "边类型", "权重(实例数)", "来源文档数",
           "来源文档ID(前30,截断)", "来源通道", "派生规则"]
    ws.append(hdr)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in recs:
        ws.append([r["u"], r["v"], r["type"], r["weight"], r["n_source_docs"],
                   r["source_doc_ids"], r["source_channel"], r["derived_by_rule"]])
    widths = [34, 34, 8, 12, 10, 60, 34, 16]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A2"
    wb.save(p)
    (B85 / "T4_EDGES_DONE").touch()
    print(f"    {p} <- 事理边溯源175（{len(recs)} 行）", flush=True)


def main():
    stats = step1()
    summ = step2()
    step3()
    print("== T4 完成 ==", flush=True)
    print(json.dumps({"quote_grounding": {s: v["quote_grounding_rate"]
                                          for s, v in stats["seeds"].items()},
                      "edge_provenance": {k: summ[k] for k in
                                          ("graph_edges", "matched_and_tagged",
                                           "mismatch", "computed_not_in_graphml")}},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
