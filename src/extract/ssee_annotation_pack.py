#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ssee_annotation_pack.py — Batch 5 任务 4：导出人工精校队列 + IAA 子集 + 标注规范

输入：outputs/ssee_v1_0_preannotated/ssee_*.json（任务 3 产物）
输出：outputs/ssee_v1_0_annotation_pack/
  Q1_gold_test_dev_full.jsonl       全部 dev+test（~300 段）全量精校队列
  iaa_double_blind_60.json          Q1 分层 20%≈60 段双人盲标子集（Cohen's κ）
  Q2_train_high_priority.jsonl      train 中含因果/数值/L2 修复的高优先段
  Q3_train_rest.jsonl               train 其余段
  label_studio_tasks.json           Label Studio 导入格式（全量，含预标注）
  annotation_guideline_v1.md 在 notes/ 下由本脚本生成
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"
OUT = ROOT / "outputs" / "ssee_v1_0_annotation_pack"
NOTES = ROOT / "notes"


def load_all() -> list[dict]:
    recs = []
    for p in sorted(PRE.glob("ssee_*.json")):
        recs.append(json.loads(p.read_text(encoding="utf-8")))
    return recs


def priority_flags(rec: dict) -> dict:
    fx = rec["repair"]["final_extraction"]
    n_causal = len(fx.get("causal_assertions", []))
    n_numeric = 0
    for e in fx.get("events", []):
        for k, v in (e.get("slots") or {}).items():
            if isinstance(v, (int, float)) and k.startswith("has"):
                n_numeric += 1
    for e in fx.get("entities", []):
        for k, v in (e.get("slots") or {}).items():
            if isinstance(v, (int, float)) and k.startswith("has"):
                n_numeric += 1
    l2_repaired = any(isinstance(c.get("k"), int) and c["k"] > 0
                      for c in rec["repair"].get("l2_curve", []))
    return {"has_causal": n_causal > 0, "n_causal": n_causal,
            "has_numeric": n_numeric > 0, "n_numeric": n_numeric,
            "l2_repaired": l2_repaired}


def to_label_studio(rec: dict) -> dict:
    """Label Studio 任务格式：原文 + 预标注（JSON 串放在 meta，供人工对照修改）。"""
    fx = rec["repair"]["final_extraction"]
    return {
        "id": rec["text_id"],
        "data": {
            "text": rec["text"],
            "ssee_id": rec["text_id"],
            "issue": rec["issue"],
            "split": rec["split"],
            "weak_tags": ", ".join(rec.get("tags", [])) or "(负例)",
            "preannotation": json.dumps(fx, ensure_ascii=False, indent=1),
        },
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    NOTES.mkdir(parents=True, exist_ok=True)
    recs = load_all()
    if not recs:
        print("[pack] 未找到预标注结果，先跑任务 3")
        return 1
    for r in recs:
        r["flags"] = priority_flags(r)

    dev_test = [r for r in recs if r["split"] in ("dev", "test")]
    train = [r for r in recs if r["split"] == "train"]
    q2 = [r for r in train if r["flags"]["has_causal"] or r["flags"]["has_numeric"]
          or r["flags"]["l2_repaired"]]
    q3 = [r for r in train if r not in q2]

    # IAA 双盲子集：Q1 按 split×事件类 分层抽 20%
    rng = random.Random(42)
    strata = defaultdict(list)
    for r in dev_test:
        key = (r["split"], tuple(sorted(t for t in r["tags"] if t != "ResponseMeasure")) or ("neg",))
        strata[key].append(r)
    n_iaa = max(1, round(len(dev_test) * 0.2))
    iaa = []
    keys = sorted(strata, key=lambda k: -len(strata[k]))
    while len(iaa) < n_iaa and any(strata.values()):
        for k in keys:
            if strata[k] and len(iaa) < n_iaa:
                iaa.append(strata[k].pop(rng.randrange(len(strata[k]))))
    iaa_ids = {r["text_id"] for r in iaa}

    def dump_jsonl(rows, name):
        p = OUT / name
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
                     encoding="utf-8")
        return p

    # 人工可读精简行（CSV 风格 JSONL：text + 预标注压平 + 链接摘要）
    def flat(r):
        fx = r["repair"]["final_extraction"]
        return {
            "ssee_id": r["text_id"], "split": r["split"], "issue": r["issue"],
            "is_iaa": r["text_id"] in iaa_ids,
            "text": r["text"],
            "events": [{"id": e.get("local_id"), "class": e.get("class"),
                        "time": (e.get("slots") or {}).get("hasOccurrenceTime"),
                        "quote": (e.get("evidence_quote") or "")[:200]}
                       for e in fx.get("events", [])],
            "causals": [{"class": c.get("class"), "cause": c.get("cause"),
                         "effect": c.get("effect"),
                         "quote": (c.get("evidence_quote") or "")[:200]}
                        for c in fx.get("causal_assertions", [])],
            "entities": [{"id": e.get("local_id"), "class": e.get("class"),
                          "name": (e.get("slots") or {}).get("hasObjectName"),
                          "norad": (e.get("slots") or {}).get("hasObjectID")}
                         for e in fx.get("entities", [])],
            "link": [d for d in r.get("link_details", []) if d.get("method") != "prune"],
            "flags": r["flags"],
        }

    dump_jsonl([flat(r) for r in dev_test], "Q1_gold_test_dev_full.jsonl")
    dump_jsonl([flat(r) for r in q2], "Q2_train_high_priority.jsonl")
    dump_jsonl([flat(r) for r in q3], "Q3_train_rest.jsonl")
    (OUT / "iaa_double_blind_60.json").write_text(
        json.dumps([flat(r) for r in iaa], ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "label_studio_tasks.json").write_text(
        json.dumps([to_label_studio(r) for r in dev_test + q2 + q3],
                   ensure_ascii=False, indent=1), encoding="utf-8")

    # 统计
    stat = {
        "total": len(recs),
        "Q1_dev_test": len(dev_test),
        "Q1_by_split": dict(Counter(r["split"] for r in dev_test)),
        "IAA_subset": len(iaa),
        "IAA_by_split": dict(Counter(r["split"] for r in iaa)),
        "Q2_train_high_priority": len(q2),
        "Q2_reasons": dict(Counter(
            "+".join(k for k, v in (("causal", r["flags"]["has_causal"]),
                                    ("numeric", r["flags"]["has_numeric"]),
                                    ("l2", r["flags"]["l2_repaired"])) if v)
            for r in q2)),
        "Q3_train_rest": len(q3),
    }
    (OUT / "_pack_stats.json").write_text(json.dumps(stat, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    print(json.dumps(stat, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
