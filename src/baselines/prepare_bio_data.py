#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
prepare_bio_data.py — Batch 6 任务 3.1：SSEE-Corpus → 编码器基线数据

生成两类公平子任务数据（编码器无法参与因果 JSON 生成，报告中明确范围）：
  A) 段落级 7 类事件多标签分类（标签取 C-Full 洁净事件，非弱标签）
     -> data/processed/encoder_cls_{train,dev,test}.jsonl
  B) 目标指称 BIO 序列标注（hasObjectName 原文逐字命中片段，B-OBJ/I-OBJ/O）
     -> data/processed/encoder_bio_{train,dev,test}.jsonl
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"
CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
EVENT_CLASSES_7 = ["OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent",
                   "TrackingEvent", "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent"]


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def main() -> int:
    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(CORPUS, encoding="utf-8")}
    rows = {"train": [], "dev": [], "test": []}
    bio_rows = {"train": [], "dev": [], "test": []}
    n_mentions = n_found = 0
    for p in sorted(PRE.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        sid, split = r["text_id"], r["split"]
        text = corpus[sid]["text"]
        fx = r["repair"]["final_extraction"]
        labels = sorted({e.get("class") for e in fx.get("events", [])
                         if e.get("class") in EVENT_CLASSES_7})
        rows[split].append({"ssee_id": sid, "text": text, "labels": labels})
        # BIO：目标指称逐字命中
        mentions = []
        for e in fx.get("entities", []):
            nm = norm(str((e.get("slots") or {}).get("hasObjectName") or ""))
            if len(nm) >= 3:
                mentions.append(nm)
        tokens = re.findall(r"\S+", text)
        tags = ["O"] * len(tokens)
        for nm in set(mentions):
            n_mentions += 1
            m_toks = nm.split()
            joined = [norm(t).lower() for t in tokens]
            for i in range(len(tokens) - len(m_toks) + 1):
                if joined[i:i + len(m_toks)] == [t.lower() for t in m_toks]:
                    if all(t == "O" for t in tags[i:i + len(m_toks)]):
                        tags[i] = "B-OBJ"
                        for k in range(1, len(m_toks)):
                            tags[i + k] = "I-OBJ"
                        n_found += 1
                    break
        bio_rows[split].append({"ssee_id": sid, "tokens": tokens, "tags": tags})
    for split in rows:
        (ROOT / f"data/processed/encoder_cls_{split}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in rows[split]),
            encoding="utf-8")
        (ROOT / f"data/processed/encoder_bio_{split}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in bio_rows[split]),
            encoding="utf-8")
        n_lab = sum(len(x["labels"]) for x in rows[split])
        print(f"{split}: cls {len(rows[split])} 段（标签 {n_lab} 个），bio {len(bio_rows[split])} 段")
    print(f"指称命中: {n_found}/{n_mentions}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
