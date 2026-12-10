#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
train_encoder_baseline.py — Batch 6 任务 3.2：SpaceTransformers 编码器基线

4 个编码器（RoBERTa-base / SpaceRoBERTa / SciBERT / SpaceSciBERT）× 2 子任务：
  A) 段落级 7 类事件多标签分类（micro/macro F1）
  B) 目标指称 BIO 序列标注（entity-level P/R/F1）
seed=42，单卡 3090。结果 -> outputs/baselines/encoder_results.json
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset
from transformers import (AutoModelForSequenceClassification,
                          AutoModelForTokenClassification, AutoTokenizer,
                          Trainer, TrainingArguments, set_seed)

ROOT = Path(__file__).resolve().parents[2]
EVENT_CLASSES_7 = ["OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent",
                   "TrackingEvent", "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent"]
MODELS = {
    "RoBERTa-base": ROOT / "models" / "spacetransformers" / "roberta-base",
    "SpaceRoBERTa": ROOT / "models" / "spacetransformers" / "spaceroberta",
    "SciBERT": ROOT / "models" / "spacetransformers" / "scibert",
    "SpaceSciBERT": ROOT / "models" / "spacetransformers" / "spacescibert",
}
OUT = ROOT / "outputs" / "baselines"


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8")]


# ---------- 任务 A：多标签分类 ----------

class ClsDS(Dataset):
    def __init__(self, rows, tok, max_len=384):
        self.rows, self.tok, self.max_len = rows, tok, max_len

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        enc = self.tok(r["text"], truncation=True, max_length=self.max_len,
                       padding="max_length", return_tensors="pt")
        y = torch.zeros(len(EVENT_CLASSES_7))
        for c in r["labels"]:
            y[EVENT_CLASSES_7.index(c)] = 1.0
        return {"input_ids": enc["input_ids"][0],
                "attention_mask": enc["attention_mask"][0],
                "labels": y}


def cls_metrics(pred, gold, threshold=0.5, thresholds=None):
    """pred 为概率（sigmoid 后）。threshold 全局或 thresholds 逐类数组。"""
    pred = np.array(pred)
    gold = np.array(gold).astype(int)
    if thresholds is not None:
        th = np.array(thresholds)
        pred = (pred > th.reshape(1, -1)).astype(int)
    else:
        pred = (pred > threshold).astype(int)
    tp = int(((pred == 1) & (gold == 1)).sum())
    fp = int(((pred == 1) & (gold == 0)).sum())
    fn = int(((pred == 0) & (gold == 1)).sum())
    micro_p = tp / max(tp + fp, 1)
    micro_r = tp / max(tp + fn, 1)
    micro_f = 2 * micro_p * micro_r / max(micro_p + micro_r, 1e-9)
    f1s = []
    for k in range(gold.shape[1]):
        t = int(((pred[:, k] == 1) & (gold[:, k] == 1)).sum())
        f = int(((pred[:, k] == 1) & (gold[:, k] == 0)).sum())
        n = int(((pred[:, k] == 0) & (gold[:, k] == 1)).sum())
        p_, r_ = t / max(t + f, 1), t / max(t + n, 1)
        f1s.append(2 * p_ * r_ / max(p_ + r_, 1e-9) if (p_ + r_) else 0.0)
    return {"micro_P": round(micro_p, 4), "micro_R": round(micro_r, 4),
            "micro_F1": round(micro_f, 4), "macro_F1": round(float(np.mean(f1s)), 4)}


def get_tokenizer(path):
    """RoBERTa 系分词器需 add_prefix_space=True 才能处理预切词输入（BIO）。"""
    try:
        return AutoTokenizer.from_pretrained(str(path), add_prefix_space=True)
    except (TypeError, ValueError):
        return AutoTokenizer.from_pretrained(str(path))


def run_cls(name, path, seed, epochs=8, bs=16, lr=1e-4, eval_suffix=""):
    tok = get_tokenizer(path)
    model = AutoModelForSequenceClassification.from_pretrained(
        str(path), num_labels=len(EVENT_CLASSES_7),
        problem_type="multi_label_classification", ignore_mismatched_sizes=True)
    tr = ClsDS(load_jsonl(ROOT / "data/processed/encoder_cls_train.jsonl"), tok)
    dv = ClsDS(load_jsonl(ROOT / f"data/processed/encoder_cls{eval_suffix}_dev.jsonl"), tok)
    te = ClsDS(load_jsonl(ROOT / f"data/processed/encoder_cls{eval_suffix}_test.jsonl"), tok)
    args = TrainingArguments(
        output_dir=str(OUT / f"cls_{name}"), num_train_epochs=epochs,
        per_device_train_batch_size=bs, per_device_eval_batch_size=32,
        learning_rate=lr, seed=seed, logging_steps=50, save_strategy="no",
        report_to=[], fp16=True, disable_tqdm=True)
    trainer = Trainer(model=model, args=args, train_dataset=tr, eval_dataset=dv)
    t0 = time.perf_counter()
    trainer.train()
    train_s = time.perf_counter() - t0
    # Batch 8 修复：先 sigmoid 转概率，再在 Gold Dev 上调阈（0.05~0.95 步长 0.05）
    dv_prob = 1.0 / (1.0 + np.exp(-np.asarray(trainer.predict(dv).predictions)))
    dv_gold = np.array([dv[i]["labels"].numpy() for i in range(len(dv))])
    sweep = np.arange(0.05, 0.951, 0.05)
    best_th, best_f = 0.5, -1.0
    for th in sweep:
        f = cls_metrics(dv_prob, dv_gold, float(th))["micro_F1"]
        if f > best_f:
            best_f, best_th = f, float(th)
    # 逐类最优阈值（各类独立最大化该类 F1）
    pc_ths, pc_f1s = [], []
    for k in range(len(EVENT_CLASSES_7)):
        bt, bf = 0.5, -1.0
        for th in sweep:
            m = cls_metrics(dv_prob[:, k:k + 1], dv_gold[:, k:k + 1], float(th))
            if m["micro_F1"] > bf:
                bf, bt = m["micro_F1"], float(th)
        pc_ths.append(bt)
        pc_f1s.append(bf)
    # 逐条概率落盘（可审计）
    te_prob = 1.0 / (1.0 + np.exp(-np.asarray(trainer.predict(te).predictions)))
    gold = np.array([te[i]["labels"].numpy() for i in range(len(te))])
    probs_path = OUT / f"probs_{name}{eval_suffix}_seed{seed}.jsonl"
    with open(probs_path, "w", encoding="utf-8") as f:
        for i in range(len(te)):
            f.write(json.dumps({"idx": i, "probs": [round(float(x), 4) for x in te_prob[i]],
                                "gold": [int(x) for x in gold[i]]}) + "\n")
    m = cls_metrics(te_prob, gold, best_th)
    m_pc = cls_metrics(te_prob, gold, thresholds=pc_ths)
    m["threshold_dev"] = round(best_th, 2)
    m["dev_micro_F1"] = round(best_f, 4)
    m["train_seconds"] = round(train_s, 1)
    m["prob_range"] = [round(float(te_prob.min()), 4), round(float(te_prob.max()), 4)]
    m["per_class_thresholds"] = [round(t, 2) for t in pc_ths]
    m["per_class_threshold_metrics"] = {k: v for k, v in m_pc.items()}
    del model, trainer
    torch.cuda.empty_cache()
    return m


# ---------- 任务 B：BIO 序列标注 ----------

class BioDS(Dataset):
    def __init__(self, rows, tok, max_len=384):
        self.rows, self.tok, self.max_len = rows, tok, max_len
        self.lab2id = {"O": 0, "B-OBJ": 1, "I-OBJ": 2}

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        enc = self.tok(r["tokens"], is_split_into_words=True, truncation=True,
                       max_length=self.max_len, padding="max_length", return_tensors="pt")
        ws = enc.word_ids(0)
        labels = [-100] * self.max_len
        prev = None
        for pos, w in enumerate(ws):
            if w is None:
                continue
            t = r["tags"][w]
            if w != prev or t == "O":
                labels[pos] = self.lab2id[t]
            else:  # 词内后续子词：B 转 I
                labels[pos] = self.lab2id["I-OBJ" if t == "B-OBJ" else t]
            prev = w
        return {"input_ids": enc["input_ids"][0],
                "attention_mask": enc["attention_mask"][0],
                "labels": torch.tensor(labels)}


def bio_entities(tags):
    ents, cur = set(), None
    for i, t in enumerate(tags):
        if t == "B-OBJ":
            cur = [i, i]
        elif t == "I-OBJ" and cur:
            cur[1] = i
        else:
            if cur:
                ents.add(tuple(cur))
            cur = None
    if cur:
        ents.add(tuple(cur))
    return ents


def run_bio(name, path, seed, epochs=8, bs=16, lr=1e-4, eval_suffix=""):
    tok = get_tokenizer(path)
    model = AutoModelForTokenClassification.from_pretrained(
        str(path), num_labels=3, ignore_mismatched_sizes=True)
    tr = BioDS(load_jsonl(ROOT / "data/processed/encoder_bio_train.jsonl"), tok)
    dv = BioDS(load_jsonl(ROOT / f"data/processed/encoder_bio{eval_suffix}_dev.jsonl"), tok)
    te = BioDS(load_jsonl(ROOT / f"data/processed/encoder_bio{eval_suffix}_test.jsonl"), tok)
    args = TrainingArguments(
        output_dir=str(OUT / f"bio_{name}"), num_train_epochs=epochs,
        per_device_train_batch_size=bs, per_device_eval_batch_size=32,
        learning_rate=lr, seed=seed, logging_steps=50, save_strategy="no",
        report_to=[], fp16=True, disable_tqdm=True)
    trainer = Trainer(model=model, args=args, train_dataset=tr, eval_dataset=dv)
    t0 = time.perf_counter()
    trainer.train()
    train_s = time.perf_counter() - t0
    logits = trainer.predict(te).predictions
    tp = fp = fn = 0
    for i in range(len(te)):
        pred_ids = logits[i].argmax(-1)
        mask = te[i]["labels"].numpy() != -100
        gold_tags = [("O", "B-OBJ", "I-OBJ")[x] for x in te[i]["labels"].numpy()[mask]]
        pred_tags = [("O", "B-OBJ", "I-OBJ")[x] for x in pred_ids[mask]]
        g, p = bio_entities(gold_tags), bio_entities(pred_tags)
        tp += len(g & p)
        fp += len(p - g)
        fn += len(g - p)
    p_ = tp / max(tp + fp, 1)
    r_ = tp / max(tp + fn, 1)
    f_ = 2 * p_ * r_ / max(p_ + r_, 1e-9)
    del model, trainer
    torch.cuda.empty_cache()
    return {"entity_P": round(p_, 4), "entity_R": round(r_, 4),
            "entity_F1": round(f_, 4), "train_seconds": round(train_s, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--models", default=",".join(MODELS))
    ap.add_argument("--tasks", default="cls,bio")
    ap.add_argument("--eval-suffix", default="", help="dev/test 数据后缀，如 _gold")
    ap.add_argument("--out-name", default="encoder_results.json")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    set_seed(args.seed)
    results = {}
    rp = OUT / args.out_name
    if rp.exists():
        results = json.loads(rp.read_text())
    for name in args.models.split(","):
        path = MODELS[name]
        results.setdefault(name, {})
        if "cls" in args.tasks and "cls" not in results[name]:
            print(f"[{name}] 分类任务…", flush=True)
            results[name]["cls"] = run_cls(name, path, args.seed, eval_suffix=args.eval_suffix)
            rp.write_text(json.dumps(results, ensure_ascii=False, indent=2))
            print(f"  {results[name]['cls']}", flush=True)
        if "bio" in args.tasks and "bio" not in results[name]:
            print(f"[{name}] BIO 任务…", flush=True)
            results[name]["bio"] = run_bio(name, path, args.seed, eval_suffix=args.eval_suffix)
            rp.write_text(json.dumps(results, ensure_ascii=False, indent=2))
            print(f"  {results[name]['bio']}", flush=True)
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    main()
