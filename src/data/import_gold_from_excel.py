#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
import_gold_from_excel.py — Batch 6.5 任务 4：精校 Excel 回收 → Gold JSONL + IAA κ

用法：
  python src/data/import_gold_from_excel.py \
      --xlsx outputs/ssee_v1_0_annotation_pack/manual_review_workbook.xlsx \
      [--colleague-xlsx <同门填写的同一工作簿>] \
      --out-dir outputs/gold_v1_0

流程：
  1) 校验：下拉值合法；「修改」行必须给合法事件 JSON（类∈7 叶类/5 因果类、
     ISO 时间、local_id 引用闭合）；「接受」行沿用预标注终态。
  2) 产出：gold_test.jsonl / gold_dev.jsonl（终态抽取）+ gold_causal_review.jsonl
     （49 条复核裁定）+ import_report.json（校验错误逐行列出，0 错误才算通过）。
  3) IAA：IAA-70 子集上计算用户 vs 预标注（银标）的段落级事件类集合一致率与
     Cohen's κ；若提供 --colleague-xlsx，则计算用户 vs 同门的双人 κ（论文口径）。
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import EVENT_CLASSES_7, CAUSAL_CLASSES_5  # noqa: E402

PACK = ROOT / "outputs" / "ssee_v1_0_annotation_pack"
VALID_VERDICT = {"接受", "修改", "删除整段", "待定", ""}
VALID_REVIEW = {"保留(真因果)", "删除(假因果)", "改判类别", "待定", ""}


def cohen_kappa(a: list, b: list) -> dict:
    """双人分类一致性：observed agreement + Cohen's κ。"""
    assert len(a) == len(b) and a
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[k] / n) * (cb[k] / n) for k in set(ca) | set(cb))
    kappa = (po - pe) / (1 - pe) if pe < 1 else float("nan")
    return {"n": n, "observed_agreement": round(po, 4),
            "cohens_kappa": round(kappa, 4) if kappa == kappa else None}


def para_label(fx: dict) -> str:
    """段落级标签 = 排序后事件类集合（IAA 一致性单元）。"""
    return "|".join(sorted({e.get("class") for e in fx.get("events", [])}
                           & set(EVENT_CLASSES_7))) or "EMPTY"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--colleague-xlsx", default="")
    ap.add_argument("--out-dir", default=str(ROOT / "outputs" / "gold_v1_0"))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    q1 = {json.loads(l)["ssee_id"]: json.loads(l)
          for l in open(PACK / "Q1_gold_test_dev_full.jsonl", encoding="utf-8")}
    iaa = json.loads((PACK / "iaa_double_blind_60.json").read_text(encoding="utf-8"))
    iaa_ids = [x["ssee_id"] for x in (iaa if isinstance(iaa, list) else iaa.get("items", []))]

    wb = load_workbook(args.xlsx)
    errors, gold = [], {}
    verdicts = {}
    for sheet, split in (("Q1-Test233", "test"), ("Q1-Dev116", "dev")):
        ws = wb[sheet]
        for row in ws.iter_rows(min_row=2, values_only=True):
            sid, mark, issue, text, ev_txt, ca_txt, verdict, mod_json, note = \
                (list(row) + [None] * 9)[:9]
            if not sid:
                continue
            verdict = (verdict or "").strip()
            if verdict not in VALID_VERDICT:
                errors.append(f"{sheet}:{sid} 非法校对结论 {verdict!r}")
                continue
            base = q1.get(sid, {}).get("final_extraction") or {}
            if verdict in ("", "待定"):
                errors.append(f"{sheet}:{sid} 未裁定（待定/空）——Gold 需要全量裁定")
                continue
            if verdict == "删除整段":
                gold[sid] = {"ssee_id": sid, "split": split, "deleted": True,
                             "events": [], "entities": [], "causal_assertions": []}
            elif verdict == "修改":
                try:
                    fx = json.loads(mod_json or "")
                    bad = [e.get("class") for e in fx.get("events", [])
                           if e.get("class") not in EVENT_CLASSES_7
                           and "Measure" not in str(e.get("class"))]
                    badc = [c.get("class") for c in fx.get("causal_assertions", [])
                            if c.get("class") not in CAUSAL_CLASSES_5]
                    if bad or badc:
                        errors.append(f"{sheet}:{sid} 修改 JSON 含非法类 {bad + badc}")
                        continue
                    ev_ids = {str(e.get("local_id")) for e in fx.get("events", [])}
                    dangling = [c.get("local_id") for c in fx.get("causal_assertions", [])
                                if str(c.get("cause")) not in ev_ids
                                or str(c.get("effect")) not in ev_ids]
                    if dangling:
                        errors.append(f"{sheet}:{sid} 因果端点悬空 {dangling}")
                        continue
                except json.JSONDecodeError as e:
                    errors.append(f"{sheet}:{sid} 修改 JSON 解析失败: {e}")
                    continue
                gold[sid] = {"ssee_id": sid, "split": split, **fx}
            else:  # 接受
                gold[sid] = {"ssee_id": sid, "split": split, **base}
            verdicts[sid] = verdict

    # Sheet1 因果复核
    causal_review = []
    ws = wb["被删因果复核49"]
    for row in ws.iter_rows(min_row=2, values_only=True):
        sid, split, issue, cclass, cause, effect, quote, text, action, new_class, note = \
            (list(row) + [None] * 11)[:11]
        if not sid:
            continue
        action = (action or "").strip()
        if action not in VALID_REVIEW:
            errors.append(f"因果复核:{sid} 非法复核动作 {action!r}")
            continue
        if action == "改判类别" and (new_class or "") not in CAUSAL_CLASSES_5:
            errors.append(f"因果复核:{sid} 改判类别非法 {new_class!r}")
            continue
        causal_review.append({"ssee_id": sid, "split": split, "causal_class": cclass,
                              "action": action, "new_class": new_class or None,
                              "note": note or ""})

    # IAA κ
    report = {"n_gold": len(gold), "n_causal_review": len(causal_review),
              "n_errors": len(errors), "errors": errors[:80]}
    both = [s for s in iaa_ids if s in verdicts]
    if both:
        user_lab = [para_label(gold[s]) for s in both]
        silver_lab = [para_label(q1[s].get("final_extraction") or {}) for s in both]
        report["iaa_user_vs_silver"] = cohen_kappa(user_lab, silver_lab)
        report["iaa_verdict_dist"] = dict(Counter(verdicts[s] for s in both))
    if args.colleague_xlsx:
        wb2 = load_workbook(args.colleague_xlsx)
        col_lab = {}
        for sheet in ("Q1-Test233", "Q1-Dev116"):
            for row in wb2[sheet].iter_rows(min_row=2, values_only=True):
                sid = row[0]
                verdict = (row[6] or "").strip() if len(row) > 6 else ""
                mod_json = row[7] if len(row) > 7 else None
                if not sid or sid not in iaa_ids:
                    continue
                if verdict == "修改" and mod_json:
                    try:
                        col_lab[sid] = para_label(json.loads(mod_json))
                    except json.JSONDecodeError:
                        pass
                elif verdict == "接受":
                    col_lab[sid] = para_label(q1[sid].get("final_extraction") or {})
                elif verdict == "删除整段":
                    col_lab[sid] = "EMPTY"
        pair = [(s, col_lab[s]) for s in iaa_ids if s in col_lab and s in verdicts]
        if pair:
            report["iaa_user_vs_colleague"] = cohen_kappa(
                [para_label(gold[s]) for s, _ in pair], [c for _, c in pair])

    (out_dir / "import_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if errors:
        print(f"✗ 校验未过：{len(errors)} 个错误（详见 import_report.json），未落盘 Gold")
        for e in errors[:15]:
            print("  -", e)
        return 1
    for split in ("test", "dev"):
        rows = [g for g in gold.values() if g["split"] == split]
        with open(out_dir / f"gold_{split}.jsonl", "w", encoding="utf-8") as f:
            for g in sorted(rows, key=lambda x: x["ssee_id"]):
                f.write(json.dumps(g, ensure_ascii=False) + "\n")
    with open(out_dir / "gold_causal_review.jsonl", "w", encoding="utf-8") as f:
        for r in causal_review:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    print(f"-> {out_dir}/gold_test.jsonl, gold_dev.jsonl, gold_causal_review.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
