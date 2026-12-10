#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aggregate_loop_stats.py — 汇总评测目录的 SHACL 闭环统计（Preflight 通过 / 违规 / VPD / VPT / L2 收敛曲线）。

loop 目录（含 repair 记录）：直接聚合 b_v1 / c_l1 / c_full 三阶段。
raw 目录（仅 extraction）：调用 repair_pipeline.map_and_validate 现场映射+验证（Pool 并行）。

用法：
  python src/eval/aggregate_loop_stats.py --dirs D1 D2 ... --out outputs/gold_v1_0/b7_shacl_stats.json
"""
import argparse
import json
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))


def _stage_stats(samples, key):
    n = len(samples)
    triples = viol = passed = formal_ran = 0
    for r in samples:
        st = r["repair"].get(key) or {}
        triples += st.get("triples", 0)
        viol += st.get("n_violations", 0)
        formal_ran += 1 if st.get("formal_ran") else 0
        if st.get("formal_ran") and st.get("n_violations", 0) == 0:
            passed += 1
    return {"n": n, "formal_ran": formal_ran, "preflight_pass": passed,
            "triples": triples, "violations": viol,
            "VPD": round(viol / n, 2) if n else 0,
            "VPT": round(100.0 * viol / triples, 2) if triples else 0.0}


def aggregate_loop(d: Path):
    samples = []
    for f in sorted(d.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if "repair" in rec:
            samples.append(rec)
    out = {"mode": "loop", "n": len(samples)}
    for key in ("b_v1", "c_l1", "c_full"):
        out[key] = _stage_stats(samples, key)
    # L2 收敛曲线：按轮次 k 汇总违规数与参与页数
    curve = {}
    for r in samples:
        for pt in r["repair"].get("l2_curve", []):
            k = pt.get("k", 0)
            c = curve.setdefault(k, {"violations": 0, "pages": 0})
            c["violations"] += pt.get("n_violations", 0)
            c["pages"] += 1
    out["l2_curve"] = {str(k): curve[k] for k in sorted(curve, key=str)}
    # 修复动作直方图
    acts = Counter()
    for r in samples:
        for entry in r["repair"].get("repair_log", []):
            acts[entry.get("action", "?") if isinstance(entry, dict) else str(entry)] += 1
    out["repair_actions"] = dict(acts.most_common())
    return out


def _validate_one(job):
    tid, ex = job
    try:
        from repair_pipeline import map_and_validate
        return tid, map_and_validate(ex, tid)
    except Exception as e:  # noqa: BLE001
        return tid, {"triples": 0, "formal_ran": False, "n_violations": -1,
                     "formal_error": f"{type(e).__name__}: {e}"}


def aggregate_raw(d: Path, workers=8):
    jobs = []
    for f in sorted(d.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        ex = rec.get("extraction")
        if isinstance(ex, dict):
            jobs.append((rec.get("text_id", f.stem), ex))
    with Pool(workers) as pool:
        results = pool.map(_validate_one, jobs)
    n = len(results)
    triples = viol = passed = formal_ran = errors = 0
    for _, st in results:
        triples += st.get("triples", 0)
        v = st.get("n_violations", 0)
        if v < 0:
            errors += 1
            continue
        viol += v
        formal_ran += 1 if st.get("formal_ran") else 0
        if st.get("formal_ran") and v == 0:
            passed += 1
    return {"mode": "raw", "n": n, "validate_errors": errors,
            "b_v1": {"n": n, "formal_ran": formal_ran, "preflight_pass": passed,
                     "triples": triples, "violations": viol,
                     "VPD": round(viol / n, 2) if n else 0,
                     "VPT": round(100.0 * viol / triples, 2) if triples else 0.0}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    out = {}
    for ds in a.dirs:
        d = Path(ds)
        if not d.is_dir():
            print(f"[skip] {ds} 不存在")
            continue
        first = next(iter(sorted(d.glob("*.json"))), None)
        is_loop = False
        if first:
            try:
                is_loop = "repair" in json.loads(first.read_text(encoding="utf-8"))
            except Exception:
                pass
        key = "/".join(d.parts[-2:]) if d.parts[-2] != "eval_b7" else d.name
        print(f"[agg] {ds} ({'loop' if is_loop else 'raw'}) ...", flush=True)
        out[key] = aggregate_loop(d) if is_loop else aggregate_raw(d, a.workers)
        b = out[key].get("c_full") or out[key].get("b_v1")
        print(f"      preflight {b['preflight_pass']}/{b['n']}  违规 {b['violations']}  "
              f"VPT {b['VPT']}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
