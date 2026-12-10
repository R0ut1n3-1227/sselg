#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
iaa_standard.py — Batch 7 任务 4.1：IAA 标准口径补算

对 IAA-70 子集计算 NLP 领域标准一致性指标：
  1) 逐类二元 Cohen's κ（6 个 Gold 事件类各自 κ + 宏平均；Approach 金标为 0 记 n/a）
  2) 标注者间 Micro-F1（IAA-F1：以一方为参照的段落级多标签 micro P/R/F1）
两对标注者：主复核(done) vs 银标(teacher)、主复核 vs AI 二标(ai_second_70)。
同门副本填好后重跑本脚本即可秒级更新（--colleague-xlsx）。
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import EVENT_CLASSES_7  # noqa: E402

PACK = ROOT / "outputs" / "ssee_v1_0_annotation_pack"
PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"
GOLD_CLASSES = [c for c in EVENT_CLASSES_7 if c != "SpaceEvent"]


def kappa_binary(a: list, b: list) -> dict:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[k] / n) * (cb[k] / n) for k in (0, 1))
    k = (po - pe) / (1 - pe) if pe < 1 else float("nan")
    return {"po": round(po, 4), "kappa": round(k, 4) if k == k else None,
            "prevalence_a": round(ca[1] / n, 4), "prevalence_b": round(cb[1] / n, 4)}


def class_sets(fx: dict) -> set:
    return {e.get("class") for e in fx.get("events", [])} & set(GOLD_CLASSES)


def per_class_kappa(labels_a: dict, labels_b: dict, ids: list) -> dict:
    out, ks = {}, []
    for c in GOLD_CLASSES:
        a = [1 if c in labels_a[i] else 0 for i in ids]
        b = [1 if c in labels_b[i] else 0 for i in ids]
        r = kappa_binary(a, b)
        if r["prevalence_a"] == 0 and r["prevalence_b"] == 0:
            r["kappa"] = None  # 双方皆无该类，κ 无定义
        out[c] = r
        if r["kappa"] is not None:
            ks.append(r["kappa"])
    out["_macro_kappa"] = round(sum(ks) / len(ks), 4) if ks else None
    out["_n_classes_scored"] = len(ks)
    return out


def iaa_f1(labels_a: dict, labels_b: dict, ids: list) -> dict:
    tp = fp = fn = 0
    for i in ids:
        A, B = labels_a[i], labels_b[i]
        tp += len(A & B)
        fp += len(A - B)
        fn += len(B - A)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"micro_P": round(p, 4), "micro_R": round(r, 4), "micro_F1": round(f, 4),
            "tp": tp, "fp": fp, "fn": fn}


def load_user_labels(gold_dir: Path) -> dict:
    lab = {}
    for split in ("test", "dev"):
        for l in open(gold_dir / f"gold_{split}.jsonl", encoding="utf-8"):
            g = json.loads(l)
            lab[g["ssee_id"]] = set() if g.get("deleted") else class_sets(g)
    return lab


def load_silver_labels(ids: list) -> dict:
    lab = {}
    for i in ids:
        fx = json.loads((PRE / f"{i}.json").read_text(encoding="utf-8"))[
            "repair"]["final_extraction"]
        lab[i] = class_sets(fx)
    return lab


def load_xlsx_labels(path: Path, ids: list, base: dict) -> dict:
    """AI 二标/同门副本 → 标签（接受=沿用 base 银标；修改=解析 JSON；删除=空集）。"""
    wb = load_workbook(path)
    lab = {}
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
                    lab[sid] = class_sets(json.loads(mod))
                except json.JSONDecodeError:
                    pass
            elif verdict == "接受":
                lab[sid] = base.get(sid, set())
            elif verdict == "删除整段":
                lab[sid] = set()
    return lab


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold-dir", default=str(ROOT / "outputs" / "gold_v1_0"))
    ap.add_argument("--colleague-xlsx", default=str(PACK / "manual_review_workbook_ai_second_70.xlsx"))
    ap.add_argument("--out", default=str(ROOT / "outputs" / "gold_v1_0" / "iaa_standard.json"))
    args = ap.parse_args()

    iaa = json.loads((PACK / "iaa_double_blind_60.json").read_text(encoding="utf-8"))
    ids = [x["ssee_id"] for x in (iaa if isinstance(iaa, list) else iaa.get("items", []))]

    user = load_user_labels(Path(args.gold_dir))
    silver = load_silver_labels(ids)
    ids = [i for i in ids if i in user]
    report = {"n_iaa": len(ids), "classes": GOLD_CLASSES}

    report["user_vs_silver"] = {
        "per_class_kappa": per_class_kappa(user, silver, ids),
        "iaa_f1": iaa_f1(user, silver, ids)}

    col_path = Path(args.colleague_xlsx)
    if col_path.exists():
        col = load_xlsx_labels(col_path, ids, silver)
        both = [i for i in ids if i in col]
        report["user_vs_second"] = {
            "annotator_file": col_path.name, "n_covered": len(both),
            "per_class_kappa": per_class_kappa(user, col, both),
            "iaa_f1": iaa_f1(user, col, both)}

    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
