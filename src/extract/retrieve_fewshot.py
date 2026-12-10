#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
retrieve_fewshot.py — Batch 6 任务 4.1 附属：bge-m3 检索式 Few-shot 索引（CPU）

仅用 train 划分构建段落向量索引；查询时严禁命中自身（ssee_id 排除）与任何
非 train 段落（索引本身只含 train，双重防泄露）。
  构建：python src/extract/retrieve_fewshot.py build
  查询：from retrieve_fewshot import FewshotIndex; idx.search(text, k=3, exclude_id=...)
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
IDX_DIR = ROOT / "outputs" / "fewshot_index"
MODEL = ROOT / "models" / "bge-m3"


class FewshotIndex:
    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(str(MODEL), device="cpu")
        self.ids = json.loads((IDX_DIR / "train_ids.json").read_text())
        self.emb = np.load(IDX_DIR / "train_emb.npy")
        self.texts = {json.loads(l)["ssee_id"]: json.loads(l)["text"]
                      for l in open(CORPUS, encoding="utf-8")}

    def search(self, text: str, k: int = 3, exclude_id: str | None = None,
               restrict_ids: set | None = None):
        q = self.model.encode([text], normalize_embeddings=True)[0]
        sims = self.emb @ q
        order = np.argsort(-sims)
        out = []
        for i in order:
            sid = self.ids[i]
            if exclude_id and sid == exclude_id:
                continue  # 防自身
            if restrict_ids is not None and sid not in restrict_ids:
                continue  # 限定子库（如仅含因果段）
            out.append({"ssee_id": sid, "score": round(float(sims[i]), 4),
                        "text": self.texts[sid]})
            if len(out) >= k:
                break
        return out


# ---------------- 共享 few-shot 格式化（训练/推理严格同源） ----------------

def _compact_t1(fx: dict) -> str:
    evs = [{"local_id": e.get("local_id"), "class": e.get("class"),
            "time": ((e.get("slots") or {}).get("hasOccurrenceTime") or "")[:10]}
           for e in (fx.get("events") or [])[:8]]
    ents = [{"local_id": e.get("local_id"), "class": e.get("class"),
             "name": ((e.get("slots") or {}).get("hasObjectName") or "")[:40]}
            for e in (fx.get("entities") or [])[:8]]
    return json.dumps({"events": evs, "entities": ents}, ensure_ascii=False)


def _compact_t2(fx: dict) -> str:
    evs = [{"local_id": e.get("local_id"), "class": e.get("class")}
           for e in (fx.get("events") or [])[:10]]
    cs = [{"class": c.get("class"), "cause": c.get("cause"), "effect": c.get("effect"),
           "evidence_quote": (c.get("evidence_quote") or "")[:80]}
          for c in (fx.get("causal_assertions") or [])[:6]]
    return json.dumps({"events": evs, "causal_assertions": cs}, ensure_ascii=False)


def format_shots(hits: list, fx_by_id: dict, task: int, max_text: int = 220) -> str:
    """把检索命中格式化为紧凑示例块（task=1 事件抽取 / task=2 因果判别）。
    训练（build_sft_dataset）与推理（two_stage_extractor --use-fewshot）共用。"""
    if not hits:
        return ""
    lines = ["【相似示例（供参考判定尺度与输出格式，勿照抄内容）】"]
    for i, h in enumerate(hits, 1):
        fx = fx_by_id.get(h["ssee_id"]) or {}
        body = _compact_t1(fx) if task == 1 else _compact_t2(fx)
        lines.append(f"◆ 示例{i} 文本: {h['text'][:max_text]}…")
        lines.append(f"◆ 示例{i} 输出: {body}")
    return "\n".join(lines) + "\n\n"


def build() -> int:
    from sentence_transformers import SentenceTransformer
    IDX_DIR.mkdir(parents=True, exist_ok=True)
    train = [json.loads(l) for l in open(CORPUS, encoding="utf-8")]
    train = [r for r in train if r["split"] == "train"]
    model = SentenceTransformer(str(MODEL), device="cpu")
    texts = [r["text"][:2000] for r in train]
    print(f"编码 {len(texts)} 段 train（CPU）…", flush=True)
    emb = model.encode(texts, normalize_embeddings=True, batch_size=8,
                       show_progress_bar=True)
    np.save(IDX_DIR / "train_emb.npy", emb)
    (IDX_DIR / "train_ids.json").write_text(
        json.dumps([r["ssee_id"] for r in train]), encoding="utf-8")
    print(f"-> {IDX_DIR}（{len(train)} 段，dim={emb.shape[1]}）")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        sys.exit(build())
    idx = FewshotIndex()
    for hit in idx.search("The ISS performed a debris avoidance maneuver.", k=3):
        print(hit["ssee_id"], hit["score"], hit["text"][:80])
