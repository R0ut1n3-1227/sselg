#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""export_dropped_causals.py — Batch 6 任务 1：捞回 56 条 L1-0.6 被删因果全字段。

对涉事 42 段做同种子（42）重提取 + SATCAT 链接，复现 L1 步骤 0 端点解析与
0.6 机制词判定（quote 无标记词且两端事件证据亦无），输出完整删除记录。
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "extract"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "linking"))
from two_stage_extractor import process_page as extract_page  # noqa: E402
from satcat_linker import SatcatIndex, link_extraction  # noqa: E402
from repair_pipeline import CAUSAL_MARKER_RE  # noqa: E402
from openai import OpenAI  # noqa: E402

OUT = ROOT / "outputs" / "ssee_v1_0_annotation_pack" / "q_causal_dropped_56.jsonl"


def reproduce_drops(ex: dict) -> list[dict]:
    events = ex.get("events", []) or []
    entities = ex.get("entities", []) or []
    declared = {str(e.get("local_id")) for e in events} | \
               {str(e.get("local_id")) for e in entities}
    ev_ids = {str(e.get("local_id")) for e in events}
    ev_by_id = {str(e.get("local_id")): e for e in events}

    def resolve(ref):
        s = str(ref)
        if s in declared:
            return s
        cand = [d for d in declared if d.endswith("_" + s) or d.split("_", 1)[-1] == s]
        return cand[0] if len(cand) == 1 else None

    drops = []
    for c in ex.get("causal_assertions", []) or []:
        r_c, r_e = resolve(c.get("cause")), resolve(c.get("effect"))
        if r_c is None or r_e is None or r_c not in ev_ids or r_e not in ev_ids:
            continue  # 端点问题在步骤 0 删除，非 0.6
        quote = str(c.get("evidence_quote") or c.get("evidence") or "")
        if quote and not CAUSAL_MARKER_RE.search(quote):
            anchor = (CAUSAL_MARKER_RE.search(str(ev_by_id[r_c].get("evidence_quote") or ""))
                      or CAUSAL_MARKER_RE.search(str(ev_by_id[r_e].get("evidence_quote") or "")))
            if not anchor:
                drops.append({
                    "causal_local_id": c.get("local_id"),
                    "causal_class": c.get("class"),
                    "cause": {"local_id": r_c,
                              "class": ev_by_id[r_c].get("class"),
                              "evidence": (ev_by_id[r_c].get("evidence_quote") or "")[:200]},
                    "effect": {"local_id": r_e,
                               "class": ev_by_id[r_e].get("class"),
                               "evidence": (ev_by_id[r_e].get("evidence_quote") or "")[:200]},
                    "evidence_quote": quote,
                    "hasCausalMechanism": (c.get("slots") or {}).get("hasCausalMechanism"),
                })
    return drops


def main() -> int:
    ids = set(json.load(open("/tmp/dropped_para_ids.json")))
    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl")}
    todo = [corpus[i] for i in sorted(ids) if i in corpus]
    print(f"重提取 {len(todo)} 段…", flush=True)
    client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="EMPTY")
    idx = SatcatIndex()

    def one(r):
        ex, _ = extract_page(client, "qwen14b", {"text_id": r["ssee_id"], "text": r["text"]}, 42)
        linked, _ = link_extraction(json.loads(json.dumps(ex)), idx)
        return r, reproduce_drops(linked)

    n = 0
    with OUT.open("w", encoding="utf-8") as f, ThreadPoolExecutor(4) as tp:
        for r, drops in tp.map(one, todo):
            for d in drops:
                rec = {"ssee_id": r["ssee_id"], "split": r["split"], "issue": r["issue"],
                       "text": r["text"], **d,
                       "review_action": "□ 捞回(改类/保留)  □ 维持删除",
                       "review_note": ""}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n += 1
    print(f"-> {OUT}（{n} 条）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
