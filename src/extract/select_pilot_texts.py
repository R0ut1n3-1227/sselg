#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
select_pilot_texts.py — 从 pilot 语料选取 25–30 页文本（A/B 抽取试点用）

选取策略（确定性，可复现）：
  1. 正例页：6 份 adjudicated + 1 份 reannotation（centaur 无 adjudicated）标注中
     事件 trigger 覆盖的页面，按标注事件数降序；
  2. 负例对照页：同一批文档内无事件标注的页面，按文本长度降序补足到 --target 页。
输出：data/processed/pilot_30_texts.jsonl
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PILOT = ROOT / "data" / "raw" / "pilot"


def load_cases():
    """返回 {doc: {"pages": {page: [event,...]}, "case_ids": {page: set}}}"""
    cases = {}
    ann_dir = PILOT / "adjudicated"
    files = sorted(ann_dir.glob("*.adjudicated.json"))
    # centaur 只有 annotations/ 下的版本
    extra = PILOT / "annotations" / "ODQNv29i1_centaur.reannotation.json"
    anns = [(f, "adjudicated") for f in files]
    if extra.exists():
        anns.append((extra, "reannotation"))
    for path, status in anns:
        d = json.load(open(path))
        doc = Path(d["article"]["source_pdf"]).stem
        case_id = d.get("sample_id", path.stem)
        slot = cases.setdefault(doc, {"pages": {}, "case_ids": {}})
        for ev in d.get("events", []):
            pg = ev.get("trigger", {}).get("pdf_page")
            if pg is None:
                continue
            slot["pages"].setdefault(pg, []).append(ev)
            slot["case_ids"].setdefault(pg, set()).add(f"{case_id}({status})")
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=28)
    ap.add_argument("--out", default=str(ROOT / "data" / "processed" / "pilot_30_texts.jsonl"))
    args = ap.parse_args()

    cases = load_cases()
    # 全文页面索引
    pages = {}  # (doc, page) -> text record
    for jf in sorted((PILOT / "text").glob("*.jsonl")):
        for line in open(jf):
            r = json.loads(line)
            pages[(r["document_id"], r["pdf_page"])] = r

    positive, negative = [], []
    for (doc, pg), rec in sorted(pages.items()):
        evs = cases.get(doc, {}).get("pages", {}).get(pg, [])
        item = {
            "text_id": f"{doc}_p{pg:02d}",
            "document_id": doc,
            "pdf_page": pg,
            "text": rec["text"],
            "n_annotated_events": len(evs),
            "annotated_event_types": sorted({e.get("event_type", "?") for e in evs}),
            "ontology_class_candidates": sorted({e.get("ontology_class_candidate", "?") for e in evs if e.get("ontology_class_candidate")}),
            "case_ids": sorted(cases.get(doc, {}).get("case_ids", {}).get(pg, set())),
        }
        (positive if evs else negative).append(item)

    positive.sort(key=lambda x: (-x["n_annotated_events"], x["text_id"]))
    # 负例对照选中等长度页（~2000 字符），避免长页挤爆 4096 上下文
    negative.sort(key=lambda x: (abs(len(x["text"]) - 2000), x["text_id"]))
    n_neg = max(0, args.target - len(positive))
    selected = positive + negative[:n_neg]
    for it in selected:
        it["selection"] = "positive" if it["n_annotated_events"] else "negative_control"

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        for it in selected:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"正例页 {len(positive)}，负例对照 {min(n_neg, len(negative))}，合计 {len(selected)} -> {out}")
    from collections import Counter
    c = Counter(t for it in selected for t in it["annotated_event_types"])
    print("事件类型覆盖:", dict(c.most_common()))


if __name__ == "__main__":
    main()
