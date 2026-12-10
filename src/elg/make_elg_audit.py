#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_elg_audit.py — Batch 7 任务 4.2：E5 图谱质量人工抽检工作簿

分层随机抽样：
  Sheet「实例三元组100」：全局实例图（ODQN 1,164 段映射）按谓词分层抽 100（备 300 满额 Sheet）
  Sheet「事理边50」：SS-ELG v1 按边类型分层抽 50（备 100 满额 Sheet）
每条带原文/数据源溯源列 + 正确/错误/存疑 下拉。
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import networkx as nx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "mapping"))
from json_to_rdf_v0 import Mapper  # noqa: E402

PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"
SUMMARY = json.loads((ROOT / "outputs" / "compiler" / "schema_summary.json")
                     .read_text(encoding="utf-8"))
OUT = ROOT / "outputs" / "elg" / "elg_quality_audit.xlsx"
rng = random.Random(42)

SKIP_PRED_SUFFIX = ("hasDataID",)  # 纯内部簿记谓词不抽检


def collect_instance_triples():
    """分层池：谓词 → [(subj_local, pred, obj, text_id, quote)]"""
    mapper = Mapper(SUMMARY)
    pool = defaultdict(list)
    files = sorted(PRE.glob("ssee_*.json"))
    for p in files:
        r = json.loads(p.read_text(encoding="utf-8"))
        fx = r["repair"]["final_extraction"]
        quotes = {str(e.get("local_id")): (e.get("evidence_quote") or "")[:160]
                  for e in fx.get("events", []) + fx.get("entities", [])}
        g = mapper.map(json.loads(json.dumps(fx)), r["text_id"])
        for s, pr, o in g:
            pred = pr.split("#")[-1].split("/")[-1]
            if pred in SKIP_PRED_SUFFIX:
                continue
            s_l = str(s).split("/")[-1]
            o_l = str(o).split("/")[-1] if str(o).startswith("http") else str(o)
            pool[pred].append({"subj": s_l, "pred": pred, "obj": o_l[:120],
                               "text_id": r["text_id"], "issue": r["issue"],
                               "quote": quotes.get(s_l, "")})
    return pool


def stratified(pool: dict, total: int) -> list:
    """按谓词规模比例分层抽样。"""
    keys = sorted(pool)
    n_all = sum(len(pool[k]) for k in keys)
    picked = []
    for k in keys:
        quota = max(1, round(total * len(pool[k]) / n_all))
        picked += rng.sample(pool[k], min(quota, len(pool[k])))
    rng.shuffle(picked)
    return picked[:total]


def collect_elg_edges():
    G = nx.read_graphml(ROOT / "outputs" / "elg" / "ss_elg_v1.graphml")
    pool = defaultdict(list)
    for u, v, k, d in G.edges(keys=True, data=True):
        ev = d.get("evidence", "")
        pool[k].append({"u": u, "v": v, "type": k, "weight": d.get("weight", 1),
                        "evidence": str(ev)[:200]})
    return pool


def write_sheet(wb, name, headers, rows, widths, dropdown_col):
    ws = wb.create_sheet(name)
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    dv = DataValidation(type="list", formula1='"正确,错误,存疑"', allow_blank=True)
    ws.add_data_validation(dv)
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i) if i <= 26 else "A"].width = w
    for row in ws.iter_rows(min_row=2, max_col=len(headers)):
        dv.add(row[dropdown_col - 1])
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    return ws


def main() -> int:
    inst_pool = collect_instance_triples()
    print("实例三元组池:", {k: len(v) for k, v in sorted(inst_pool.items())})
    inst_300 = stratified(inst_pool, 300)
    inst_100 = inst_300[:100]

    edge_pool = collect_elg_edges()
    print("事理边池:", {k: len(v) for k, v in sorted(edge_pool.items())})
    edge_100 = stratified(edge_pool, 100)
    edge_50 = edge_100[:50]

    wb = Workbook()
    wb.remove(wb.active)
    hdr_i = ["#", "主语(local IRI)", "谓词", "宾语/字面值", "来源段落", "期号",
             "证据句(原文摘录)", "判定", "备注"]
    mk_i = lambda t, i: [i + 1, t["subj"], t["pred"], t["obj"], t["text_id"],
                         t["issue"], t["quote"], "", ""]
    hdr_e = ["#", "源事理节点", "目标事理节点", "边类型", "权重", "证据(来源摘录)", "判定", "备注"]
    mk_e = lambda t, i: [i + 1, t["u"], t["v"], t["type"], t["weight"],
                         t["evidence"], "", ""]

    write_sheet(wb, "实例三元组100", hdr_i, [mk_i(t, i) for i, t in enumerate(inst_100)],
                [4, 30, 22, 34, 12, 12, 60, 8, 14], 8)
    write_sheet(wb, "事理边50", hdr_e, [mk_e(t, i) for i, t in enumerate(edge_50)],
                [4, 42, 42, 9, 7, 60, 8, 14], 7)
    write_sheet(wb, "实例三元组300满额", hdr_i, [mk_i(t, i) for i, t in enumerate(inst_300)],
                [4, 30, 22, 34, 12, 12, 60, 8, 14], 8)
    write_sheet(wb, "事理边100满额", hdr_e, [mk_e(t, i) for i, t in enumerate(edge_100)],
                [4, 42, 42, 9, 7, 60, 8, 14], 7)

    ws = wb.create_sheet("填表说明", 0)
    notes = ["E5 图谱质量人工抽检（Batch 7）",
             "1. 「实例三元组100」+「事理边50」为正式抽检表（半小时可完成）；满额 Sheet 备用。",
             "2. 判定列下拉：正确 / 错误 / 存疑。",
             "3. 实例三元组来自 ODQN 1,164 段全局实例图（映射器直出，未经人工修改）；",
             "   事理边来自 SS-ELG v1（E_seq 时序 / E_pos 促进因果 / E_inh 抑制-响应 / E_state 状态转移）。",
             "4. 抽样：谓词/边类型分层比例抽样，随机种子 42，可复现。",
             "5. 论文 Table 9 填法：准确率 = 正确 / (正确+错误+存疑)，另报剔除存疑口径。"]
    for i, t in enumerate(notes, 1):
        ws.cell(row=i, column=1, value=t)
    ws.column_dimensions["A"].width = 100

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"-> {OUT}")
    print(f"   实例三元组 100(满额300) | 事理边 50(满额100) | 边池 {dict((k, len(v)) for k, v in edge_pool.items())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
