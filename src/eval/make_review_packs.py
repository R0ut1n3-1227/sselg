#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_review_packs.py — Batch 8 任务 6.2：两份聚焦人工复核 Excel。

1) review_causal_audit.xlsx：Test 12 + Dev 全部参考因果明细（双事件/方向/类型/证据句）
   + 从当前无因果 Gold 段落中分层抽样 30 段（按 split×事件有无分层，检查漏标）。
2) review_iaa_47_disagreements.xlsx：70 段双审子集中用户 Gold 与 AI 二标的分歧段落明细
   （事件标签集合差 + OrbitManeuverEvent 角色槽差异高亮）。
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from iaa_standard import class_sets  # noqa: E402

PACK = ROOT / "outputs" / "ssee_v1_0_annotation_pack"
OUT = PACK  # 复核包统一放 annotation_pack 下
GOLD_DIR = ROOT / "outputs" / "gold_v1_0"
AI_XLSX = PACK / "manual_review_workbook_ai_second_70.xlsx"

YELLOW = PatternFill("solid", fgColor="FFF2CC")
RED = Font(color="CC0000", bold=True)


def load_golds():
    golds = {}
    for split in ("test", "dev"):
        for l in open(GOLD_DIR / f"gold_{split}.jsonl", encoding="utf-8"):
            g = json.loads(l)
            g["_split"] = split
            golds[g["ssee_id"]] = g
    return golds


def corpus_texts():
    return {json.loads(l)["ssee_id"]: json.loads(l)
            for l in open(ROOT / "data/processed/ssee_v1_0_corpus.jsonl", encoding="utf-8")}


def causal_workbook(golds: dict, corpus: dict):
    wb = Workbook()
    ws = wb.active
    ws.title = "参考因果明细"
    hdr = ["#", "split", "ssee_id", "期号", "cause事件", "effect事件", "类型",
           "cause证据句", "effect证据句", "段落原文(截400)", "复核动作", "备注"]
    ws.append(hdr)
    ev_by_id = lambda g: {e["local_id"]: e for e in g.get("events", [])}
    n = 0
    for split in ("test", "dev"):
        for sid, g in sorted(golds.items()):
            if g["_split"] != split:
                continue
            for c in g.get("causal_assertions", []):
                n += 1
                evs = ev_by_id(g)
                cu, ef = evs.get(str(c.get("cause")), {}), evs.get(str(c.get("effect")), {})
                ws.append([n, split, sid, g.get("issue", ""),
                           f"{cu.get('class','?')}: {(cu.get('evidence_quote') or '')[:120]}",
                           f"{ef.get('class','?')}: {(ef.get('evidence_quote') or '')[:120]}",
                           c.get("class"),
                           (cu.get("evidence_quote") or "")[:200],
                           (ef.get("evidence_quote") or "")[:200],
                           (corpus.get(sid) or {}).get("text", "")[:400], "", ""])
    ws2 = wb.create_sheet("无因果段抽样30")
    ws2.append(["#", "split", "ssee_id", "期号", "段内事件数", "段落原文(截400)",
                "是否有因果(金标)", "漏标检查(若判有因果请填)", "备注"])
    rng = random.Random(42)
    pool_test = [s for s, g in golds.items() if g["_split"] == "test"
                 and not g.get("causal_assertions") and not g.get("deleted")]
    pool_dev = [s for s, g in golds.items() if g["_split"] == "dev"
                and not g.get("causal_assertions") and not g.get("deleted")]
    # 分层：test/dev 各按有无事件分层抽样
    def strata(pool):
        ev = [s for s in pool if golds[s].get("events")]
        no = [s for s in pool if not golds[s].get("events")]
        return ev, no
    t_ev, t_no = strata(pool_test)
    d_ev, d_no = strata(pool_dev)
    pick = (rng.sample(t_ev, 8) + rng.sample(t_no, 7)
            + rng.sample(d_ev, 8) + rng.sample(d_no, 7))
    for i, sid in enumerate(pick, 1):
        g = golds[sid]
        ws2.append([i, g["_split"], sid, g.get("issue", ""),
                    len(g.get("events", [])), (corpus.get(sid) or {}).get("text", "")[:400],
                    "无", "", ""])
    for sheet in (ws, ws2):
        for col in range(1, sheet.max_column + 1):
            sheet.column_dimensions[get_column_letter(col)].width = 22
        for c in sheet[1]:
            c.font = Font(bold=True)
    path = OUT / "review_causal_audit.xlsx"
    wb.save(path)
    return path, n, len(pick)


def load_ai_labels(ids: set):
    from openpyxl import load_workbook
    wb = load_workbook(AI_XLSX)
    lab, mod_json = {}, {}
    for sheet in ("Q1-Test233", "Q1-Dev116"):
        if sheet not in wb.sheetnames:
            continue
        for row in wb[sheet].iter_rows(min_row=2, values_only=True):
            sid = row[0]
            if not sid or sid not in ids:
                continue
            verdict = (row[6] or "").strip() if len(row) > 6 else ""
            mod = row[7] if len(row) > 7 else None
            if verdict == "修改" and mod:
                try:
                    mod_json[sid] = json.loads(mod)
                    lab[sid] = class_sets(mod_json[sid])
                except json.JSONDecodeError:
                    pass
            elif verdict == "接受":
                lab[sid] = None  # 沿用银标，下游用银标补齐
            elif verdict == "删除整段":
                lab[sid] = set()
    return lab, mod_json


def iaa_workbook(golds: dict, corpus: dict):
    from iaa_standard import load_silver_labels
    iaa70 = {r["ssee_id"] for r in json.loads((PACK / "iaa_double_blind_60.json").read_text())}
    ai_lab_raw, ai_mod = load_ai_labels(iaa70)
    silver = load_silver_labels(sorted(iaa70))
    ai_lab = {s: (ai_lab_raw[s] if ai_lab_raw[s] is not None else silver.get(s, set()))
              for s in iaa70 if s in ai_lab_raw}

    def user_set(g):
        return set() if g.get("deleted") else class_sets(g)

    def orbit_slots(ex):
        out = set()
        for e in (ex or {}).get("events", []):
            if e.get("class") == "OrbitManeuverEvent":
                for k in ("affectsObject", "involvesObject"):
                    for x in (e.get("slots") or {}).get(k) or []:
                        out.add(k)
        return out

    wb = Workbook()
    ws = wb.active
    ws.title = "分歧段落明细"
    ws.append(["#", "ssee_id", "split", "期号", "用户Gold标签", "AI二标标签",
               "仅Gold有", "仅AI有", "OrbitMnvr角色差异", "段落原文(截400)",
               "仲裁结果(填Gold对/AI对/折中)", "备注"])
    n = 0
    for sid in sorted(iaa70):
        g = golds.get(sid)
        if not g or sid not in ai_lab:
            continue
        u, a = user_set(g), ai_lab[sid]
        if u == a:
            continue
        n += 1
        oslot = ""
        if "OrbitManeuverEvent" in (u | a):
            gu = orbit_slots(g if not g.get("deleted") else {})
            ga = orbit_slots(ai_mod.get(sid)) if sid in ai_mod else (
                orbit_slots({"events": []}) if ai_lab_raw.get(sid) == set() else None)
            if ga is None:
                ga = set()  # 接受=银标，角色槽不做深比对
            diff = gu ^ ga
            if diff:
                oslot = "角色槽差异: " + ",".join(sorted(diff))
        ws.append([n, sid, g["_split"], g.get("issue", ""),
                   ",".join(sorted(u)) or "(空)", ",".join(sorted(a)) or "(空)",
                   ",".join(sorted(u - a)) or "-", ",".join(sorted(a - u)) or "-",
                   oslot, (corpus.get(sid) or {}).get("text", "")[:400], "", ""])
        for col in (7, 8, 9):
            if ws.cell(row=ws.max_row, column=col).value not in (None, "-"):
                ws.cell(row=ws.max_row, column=col).fill = YELLOW
                ws.cell(row=ws.max_row, column=col).font = RED
    for col in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(col)].width = 24
    for c in ws[1]:
        c.font = Font(bold=True)
    path = OUT / "review_iaa_47_disagreements.xlsx"
    wb.save(path)
    return path, n, len(iaa70)


def main():
    golds = load_golds()
    corpus = corpus_texts()
    p1, nc, ns = causal_workbook(golds, corpus)
    print(f"-> {p1}（参考因果 {nc} 条 + 无因果抽样 {ns} 段）")
    p2, nd, ni = iaa_workbook(golds, corpus)
    print(f"-> {p2}（70 段中分歧 {nd} 段）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
