#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
score_batch65.py — Batch 6.5 统一评分与总表装配

扫描 --dirs 下每个预测目录（raw 或 final 包装自动识别），用升级后
evaluate_ie（公平 Arg 口径 + E2 双口径标签）评分，汇总一张总表 JSON+Markdown。
E3 仅对端到端模式目录计算（oracle_e2a 目录只报 E1/E2）。
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
sys.path.insert(0, str(ROOT / "src" / "extract"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "linking"))
sys.path.insert(0, str(ROOT / "src" / "mapping"))
from evaluate_ie import evaluate_predictions, load_dir, per_para_f1, paired_bootstrap  # noqa: E402

PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"
CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"


def detect_key(d: Path) -> str:
    f = next(iter(sorted(d.glob("ssee_*.json"))), None)
    if not f:
        return "raw"
    r = json.loads(f.read_text(encoding="utf-8"))
    return "final" if "repair" in r else "raw"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="+", required=True)
    ap.add_argument("--out", default=str(ROOT / "outputs" / "baselines_test233" / "summary_table.json"))
    ap.add_argument("--e3", action="store_true", help="对端到端目录也跑 E3（慢）")
    ap.add_argument("--bootstrap-pairs", default="",
                    help="形如 dirA:dirB,dirC:dirD 的配对 bootstrap")
    ap.add_argument("--gold-jsonl", default="",
                    help="人工 Gold（gold_test.jsonl）；deleted 段按空金标严格计 FP")
    args = ap.parse_args()

    if args.gold_jsonl:
        golds = {}
        for l in open(args.gold_jsonl, encoding="utf-8"):
            g = json.loads(l)
            if g.get("split") != "test":
                continue
            if g.get("deleted"):
                golds[g["ssee_id"]] = {"events": [], "entities": [],
                                       "causal_assertions": []}
            else:
                golds[g["ssee_id"]] = {k: g.get(k, []) for k in
                                       ("events", "entities", "causal_assertions")}
        print(f"[gold] 人工金标 test {len(golds)} 段（含删除整段按空计）", flush=True)
    else:
        golds_all = load_dir(PRE, "final")
        corpus = {json.loads(l)["ssee_id"]: json.loads(l)["split"]
                  for l in open(CORPUS, encoding="utf-8")}
        golds = {k: v for k, v in golds_all.items() if corpus.get(k) == "test"}

    table = {}
    for d in args.dirs:
        d = Path(d)
        if not d.is_dir():
            print(f"跳过（不存在）: {d}")
            continue
        name = f"{d.parent.name}/{d.name}" if d.parent.name in (
            "baselines_test233", "eval_7b", "eval_7b_v2") else d.name
        preds = load_dir(d, detect_key(d))
        if not preds:
            print(f"跳过（空目录）: {d}")
            continue
        is_oracle = "e2a" in d.name
        rep = evaluate_predictions(preds, {k: golds[k] for k in preds if k in golds},
                                   run_e3=args.e3 and not is_oracle)
        rep["tag"] = ("E2a-oracle" if is_oracle else "E2b-e2e")
        table[name] = rep
        e1, e2 = rep["E1"], rep["E2"]
        print(f"[{name}] 事件F1={e1['Event-Cls-event']['F1']:.4f} "
              f"Arg-C={e1['Arg-C']['F1']:.4f} 因果pair={e2['CausalPair']['F1']:.4f} "
              f"5cls={e2['Causal-5cls-macroF1']:.4f}", flush=True)

    if args.bootstrap_pairs:
        bs_out = {}
        for pair in args.bootstrap_pairs.split(","):
            a, b = pair.split(":")
            pa = load_dir(Path(a), detect_key(Path(a)))
            pb = load_dir(Path(b), detect_key(Path(b)))
            r = paired_bootstrap(per_para_f1(pa, golds), per_para_f1(pb, golds),
                                 n_boot=1000)
            bs_out[f"{Path(a).name} vs {Path(b).name}"] = r
            print(f"[bootstrap] {Path(a).name} vs {Path(b).name}: {r}", flush=True)
        table["_bootstrap"] = bs_out

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(table, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
