#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_paper_figures.py — Batch 7 任务 5：论文全套高清矢量图（PDF + 300dpi PNG）

fig6  语料与 Gold 7 类事件 / 5 类因果分布（双子图）
fig7  Gold 逐类事件 F1 分组柱状（5 种子 error bar）——需 --with-b7 评测完成后
fig8  SHACL 违规收敛曲线（Raw→L1→L2 k=1..3，全量 1164 + Gold test-233 双线）
fig9  SS-ELG v1 核心事理演化子图（E_seq/E_pos/E_inh 三色有向边）
fig10 Kelvins 4×4 状态转移概率热力图 + θ_M 敏感性
fig11 ISS 2018–2025 半长轴 + TLE 检出机动 vs ODQN PDAM 命中 + 跨源放大窗
"""
import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs" / "paper_figures"
OUT.mkdir(parents=True, exist_ok=True)

# Okabe-Ito colorblind-safe palette
OI = {"blue": "#0072B2", "orange": "#E69F00", "green": "#009E73",
      "vermillion": "#D55E00", "sky": "#56B4E9", "purple": "#CC79A7",
      "yellow": "#F0E442", "black": "#000000"}
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 10,
    "axes.labelsize": 9, "legend.fontsize": 8, "xtick.labelsize": 8,
    "ytick.labelsize": 8, "figure.dpi": 300, "savefig.dpi": 300,
    "axes.spines.top": False, "axes.spines.right": False,
    "pdf.fonttype": 42, "ps.fonttype": 42})

EV7 = ["FragmentationEvent", "DetectionEvent", "OrbitManeuverEvent",
       "TrackingEvent", "CollisionRiskEvent", "DebrisRiskEvent", "ApproachEvent"]
EV_SHORT = {"FragmentationEvent": "Frag", "DetectionEvent": "Detect",
            "OrbitManeuverEvent": "OrbitMnv", "TrackingEvent": "Track",
            "CollisionRiskEvent": "CollRisk", "DebrisRiskEvent": "DebrisRisk",
            "ApproachEvent": "Approach"}
CA5 = ["DirectCausalAssertion", "IndirectCausalAssertion", "PromotingCausalAssertion",
       "InhibitingCausalAssertion", "MultiCauseAssertion"]
CA_SHORT = {"DirectCausalAssertion": "Direct", "IndirectCausalAssertion": "Indirect",
            "PromotingCausalAssertion": "Promoting",
            "InhibitingCausalAssertion": "Inhibiting", "MultiCauseAssertion": "Multi"}


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight")
    plt.close(fig)
    print(f"  -> {name}.pdf/.png")


def fig6():
    silver_ev, silver_ca = Counter(), Counter()
    for p in sorted((ROOT / "outputs/ssee_v1_0_preannotated").glob("ssee_*.json")):
        fx = json.loads(p.read_text(encoding="utf-8"))["repair"]["final_extraction"]
        for e in fx.get("events", []):
            silver_ev[e.get("class")] += 1
        for c in fx.get("causal_assertions", []):
            silver_ca[c.get("class")] += 1
    gold_ev, gold_ca = Counter(), Counter()
    for split in ("test", "dev"):
        for l in open(ROOT / "outputs/gold_v1_0" / f"gold_{split}.jsonl", encoding="utf-8"):
            g = json.loads(l)
            if g.get("deleted"):
                continue
            for e in g.get("events", []):
                gold_ev[e.get("class")] += 1
            for c in g.get("causal_assertions", []):
                gold_ca[c.get("class")] += 1

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8))
    x = np.arange(len(EV7))
    w = 0.38
    axes[0].bar(x - w / 2, [silver_ev.get(c, 0) for c in EV7], w,
                label="Silver (teacher, n=1,164 paras)", color=OI["sky"])
    axes[0].bar(x + w / 2, [gold_ev.get(c, 0) for c in EV7], w,
                label="Human Gold (test+dev)", color=OI["vermillion"])
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([EV_SHORT[c] for c in EV7], rotation=30, ha="right")
    axes[0].set_ylabel("Event instances")
    axes[0].set_title("(a) Event class distribution")
    axes[0].legend(frameon=False)
    x2 = np.arange(len(CA5))
    axes[1].bar(x2 - w / 2, [silver_ca.get(c, 0) for c in CA5], w,
                label="Silver", color=OI["sky"])
    axes[1].bar(x2 + w / 2, [gold_ca.get(c, 0) for c in CA5], w,
                label="Human Gold", color=OI["vermillion"])
    axes[1].set_xticks(x2)
    axes[1].set_xticklabels([CA_SHORT[c] for c in CA5], rotation=30, ha="right")
    axes[1].set_ylabel("Causal assertions")
    axes[1].set_title("(b) Causal class distribution")
    axes[1].legend(frameon=False)
    fig.tight_layout()
    save(fig, "fig6_corpus_dist")
    return {"silver_events": dict(silver_ev), "gold_events": dict(gold_ev),
            "silver_causals": dict(silver_ca), "gold_causals": dict(gold_ca)}


def _stage_curve(files):
    stages = ["Raw", "L1", "L2-1", "L2-2", "L2-3", "Final"]
    sums = np.zeros(len(stages))
    nviol = np.zeros(len(stages))
    n = 0
    for p in files:
        rep = json.loads(Path(p).read_text(encoding="utf-8"))
        rep = rep.get("repair", rep)
        b, c1, cf = rep.get("b_v1"), rep.get("c_l1"), rep.get("c_full")
        if not (b and c1 and cf):
            continue
        curve = {e["k"]: e["n_violations"] for e in rep.get("l2_curve", [])}
        vals = [b["n_violations"], c1["n_violations"],
                curve.get(1, c1["n_violations"]), curve.get(2, curve.get(1, 0)),
                curve.get(3, curve.get(2, 0)), cf["n_violations"]]
        sums += np.array(vals, dtype=float)
        nviol += np.array([v > 0 for v in vals], dtype=float)
        n += 1
    return stages, sums / n, 100 * nviol / n, n


def fig8():
    full = sorted((ROOT / "outputs/ssee_v1_0_preannotated").glob("ssee_*.json"))
    gold = sorted((ROOT / "outputs/eval_7b_v2/v2_loop").glob("ssee_*.json"))
    st, mean_f, pct_f, nf = _stage_curve(full)
    _, mean_g, pct_g, ng = _stage_curve(gold)
    x = np.arange(len(st))
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8))
    axes[0].plot(x, mean_f, "o-", color=OI["blue"],
                 label=f"Full corpus (n={nf})")
    axes[0].plot(x, mean_g, "s--", color=OI["vermillion"],
                 label=f"QLoRA-v2 loop, test-233 (n={ng})")
    axes[0].set_xticks(x); axes[0].set_xticklabels(st, rotation=20)
    axes[0].set_ylabel("Mean SHACL violations / para")
    axes[0].set_title("(a) Violations per paragraph")
    axes[0].legend(frameon=False)
    axes[1].plot(x, pct_f, "o-", color=OI["blue"], label="Full corpus")
    axes[1].plot(x, pct_g, "s--", color=OI["vermillion"], label="test-233")
    axes[1].set_xticks(x); axes[1].set_xticklabels(st, rotation=20)
    axes[1].set_ylabel("Paragraphs with ≥1 violation (%)")
    axes[1].set_title("(b) Violation rate")
    axes[1].legend(frameon=False)
    fig.tight_layout()
    save(fig, "fig8_shacl_convergence")
    return {"stages": st, "full_mean": mean_f.round(4).tolist(),
            "full_pct": pct_f.round(2).tolist(),
            "gold_mean": mean_g.round(4).tolist(),
            "gold_pct": pct_g.round(2).tolist()}


def fig9():
    import networkx as nx
    G = nx.read_graphml(ROOT / "outputs" / "elg" / "ss_elg_v1.graphml")
    deg = {n: d.get("n_instances", 0) for n, d in G.nodes(data=True)
           if d.get("layer") == "event_schema"}
    keep = {n for n, _ in sorted(deg.items(), key=lambda kv: -kv[1])[:12]}
    # 强制纳入多源 R3/R4 链节点（TLE 机动 → 接近 → 风险），保证跨源主干可见
    for n in deg:
        if n.startswith("ApproachEvent") or \
                (n.startswith("CollisionRiskEvent") and "Payload×SpaceDebris" in n):
            keep.add(n)
    H = G.subgraph(keep).copy()
    # MultiDiGraph → 聚合同端点边用于绘制（保留类型权重和）
    edges = {}
    for u, v, k, d in H.edges(keys=True, data=True):
        key = (u, v, k)
        edges[key] = edges.get(key, 0) + float(d.get("weight", 1))
    pos = nx.spring_layout(H.to_undirected(), seed=42, k=1.4)
    fig, ax = plt.subplots(figsize=(7.6, 5.6))
    color = {"E_seq": OI["sky"], "E_pos": OI["vermillion"], "E_inh": OI["green"]}
    style = {"E_seq": "-", "E_pos": "-", "E_inh": "--"}
    for (u, v, k), w in edges.items():
        rad = 0.12 if k != "E_seq" else 0.05
        ax.annotate("", xy=pos[v], xytext=pos[u],
                    arrowprops=dict(arrowstyle="-|>", color=color.get(k, "gray"),
                                    lw=0.6 + 0.5 * np.log1p(w),
                                    linestyle=style.get(k, "-"),
                                    connectionstyle=f"arc3,rad={rad}",
                                    shrinkA=18, shrinkB=18, alpha=0.85))
    sizes = [80 + 14 * deg[n] for n in H.nodes()]
    nx.draw_networkx_nodes(H, pos, node_size=sizes, node_color="#F5F5F5",
                           edgecolors=OI["blue"], linewidths=1.1, ax=ax)
    labels = {n: n.replace("Event", "").replace("⟨", "\n⟨") for n in H.nodes()}
    nx.draw_networkx_labels(H, pos, labels=labels, font_size=6.2, ax=ax)
    from matplotlib.lines import Line2D
    handles = [Line2D([0], [0], color=color[k], ls=style[k], lw=2,
                      label={"E_seq": "$E_{seq}$ temporal", "E_pos": "$E_{pos}$ causal",
                             "E_inh": "$E_{inh}$ inhibitory/response"}[k])
               for k in ("E_seq", "E_pos", "E_inh")]
    ax.legend(handles=handles, loc="upper left", frameon=False)
    ax.set_title("SS-ELG v1 core event-logic subgraph (top schema nodes + multisource "
                 "R3/R4 chain; node size = instances, edge width = weight)")
    ax.axis("off")
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    ax.set_xlim(min(xs) - 0.28, max(xs) + 0.28)
    ax.set_ylim(min(ys) - 0.22, max(ys) + 0.22)
    fig.tight_layout()
    save(fig, "fig9_sselg_subgraph")
    return {"nodes": H.number_of_nodes(), "edge_records": len(edges)}


def fig10():
    d = json.loads((ROOT / "outputs/kelvins_full/kelvins_full_b3_stats.json")
                   .read_text(encoding="utf-8"))["baseline"]
    prob = np.array(d["transition_prob_matrix"]["matrix"])
    order = d["transition_count_matrix"]["states_order"]
    sweep = json.loads((ROOT / "outputs/kelvins_full/kelvins_full_b3_stats.json")
                       .read_text(encoding="utf-8"))["theta_M_sweep"]
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.1))
    im = axes[0].imshow(prob, cmap="Blues", vmin=0, vmax=1)
    for i in range(4):
        for j in range(4):
            axes[0].text(j, i, f"{prob[i, j]:.3f}", ha="center", va="center",
                         fontsize=7.5,
                         color="white" if prob[i, j] > 0.55 else "black")
    axes[0].set_xticks(range(4)); axes[0].set_yticks(range(4))
    axes[0].set_xticklabels(order, rotation=30, ha="right")
    axes[0].set_yticklabels(order)
    axes[0].set_xlabel("Next state"); axes[0].set_ylabel("Current state")
    axes[0].set_title("(a) Empirical 4×4 transition probabilities\n(13,154 conjunctions, 162,634 snapshots)")
    fig.colorbar(im, ax=axes[0], fraction=0.046)
    th = [s["theta_M"] for s in sweep]
    warn = [s["state_distribution"].get("Warning", 0) for s in sweep]
    att = [s["state_distribution"].get("Attention", 0) for s in sweep]
    ax2 = axes[1]
    ax2.plot(range(len(th)), att, "o-", color=OI["sky"], label="Attention snapshots")
    ax2.plot(range(len(th)), warn, "s-", color=OI["vermillion"], label="Warning snapshots")
    ax2.set_xticks(range(len(th)))
    ax2.set_xticklabels([f"{t:g}" for t in th], rotation=30)
    ax2.set_xlabel(r"Warning threshold $\theta_M$")
    ax2.set_ylabel("Snapshot count")
    ax2.set_yscale("log")
    ax2.set_title("(b) $\\theta_M$ sensitivity")
    ax2.legend(frameon=False)
    fig.tight_layout()
    save(fig, "fig10_kelvins_heatmap")
    return {"prob_matrix": prob.tolist(), "theta_sweep_n": len(th)}


def fig11():
    sys.path.insert(0, str(ROOT / "src" / "mapping"))
    from tle_maneuver_detector import load_series, daily_median
    TLE = ROOT / "data" / "raw" / "tle"
    iss = daily_median(load_series([TLE / "iss_25544_2018_2021.csv",
                                    TLE / "iss_25544_2022_2025.csv"], "25544"))
    det = json.loads((ROOT / "outputs/tle/tle_detected_events.json")
                     .read_text(encoding="utf-8"))["0.25"]["iss"]
    pdam = json.loads((ROOT / "data/processed/iss_odqn_pdam_dates.json")
                      .read_text(encoding="utf-8"))["exact"]
    evalr = json.loads((ROOT / "outputs/tle/tle_detection_eval.json")
                       .read_text(encoding="utf-8"))["0.25"]
    hit_dates = {h["pdam"] for h in evalr["pdam_hits"]}

    dates = [datetime.combine(d["date"], datetime.min.time()) for d in iss]
    avals = [d["a"] for d in iss]
    det_d = [datetime.fromisoformat(e["date"]) for e in det]
    a_by_date = {str(d["date"]): d["a"] for d in iss}
    det_a = [a_by_date.get(e["date"], np.nan) for e in det]

    fig, axes = plt.subplots(2, 1, figsize=(7.6, 5.2),
                             gridspec_kw={"height_ratios": [2.2, 1]})
    ax = axes[0]
    ax.plot(dates, avals, lw=0.5, color=OI["blue"], alpha=0.8,
            label="ISS semi-major axis (daily median)")
    ax.scatter(det_d, det_a, s=9, color=OI["orange"], zorder=3,
               label=f"TLE-detected maneuvers (n={len(det)}, Δa>0.25 km)")
    for p in pdam:
        dt = datetime.fromisoformat(p["date"])
        hit = p["date"] in hit_dates
        ax.axvline(dt, color=OI["green"] if hit else OI["vermillion"],
                   lw=1.0, alpha=0.75, ls="-" if hit else ":")
    from matplotlib.lines import Line2D
    handles, _ = ax.get_legend_handles_labels()
    handles += [Line2D([0], [0], color=OI["green"], lw=1.2,
                       label="ODQN PDAM hit (9/13)"),
                Line2D([0], [0], color=OI["vermillion"], lw=1.2, ls=":",
                       label="ODQN PDAM missed (4/13)")]
    ax.legend(handles=handles, frameon=False, loc="upper right")
    ax.set_ylabel("Semi-major axis (km)")
    ax.set_title("(a) ISS (NORAD 25544) 2018–2025: TLE maneuver detection vs published PDAMs")

    ax2 = axes[1]
    w0, w1 = datetime(2022, 11, 15), datetime(2023, 1, 5)
    seg = [(d, a) for d, a in zip(dates, avals) if w0 <= d <= w1]
    ax2.plot([s[0] for s in seg], [s[1] for s in seg], lw=1.0, color=OI["blue"])
    for dt, lab, c in ((datetime(2022, 12, 1), "TLE maneuver\n+2.11 km", OI["orange"]),
                       (datetime(2022, 12, 14), "SGP4 TCA vs 52960\n138.6 km", OI["purple"]),
                       (datetime(2022, 12, 21), "ODQN PDAM\nreport", OI["green"])):
        ax2.axvline(dt, color=c, lw=1.2)
        ax2.annotate(lab, xy=(dt, ax2.get_ylim()[0]), xytext=(dt, max(s[1] for s in seg)),
                     fontsize=6.5, ha="center", va="top", color=c)
    ax2.set_ylabel("a (km)")
    ax2.set_title("(b) Cross-source window ms_52960_2022-12-21 "
                  "(TLE maneuver → SGP4 approach → ODQN report)")
    fig.tight_layout()
    save(fig, "fig11_iss_tle_maneuver")
    return {"n_days": len(dates), "n_detected": len(det),
            "pdam_hits": len(hit_dates)}


def fig7():
    """5 种子逐类 F1（需 outputs/gold_v1_0/b7_seed_eval.json）。"""
    p = ROOT / "outputs/gold_v1_0/b7_seed_eval.json"
    if not p.exists():
        print("  [fig7] 跳过：b7_seed_eval.json 尚未生成")
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    classes = [c for c in EV7 if c != "ApproachEvent"]
    seeds = sorted(d["per_seed"].keys())
    means = [np.mean([d["per_seed"][s]["per_class"][c] for s in seeds]) for c in classes]
    stds = [np.std([d["per_seed"][s]["per_class"][c] for s in seeds]) for c in classes]
    zs = d.get("baselines", {})
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    x = np.arange(len(classes))
    w = 0.27
    ax.bar(x - w, means, w, yerr=stds, capsize=2.5, color=OI["blue"],
           label="OC-TCKE (QLoRA, 5 seeds, mean±std)")
    if "qwen7b_zeroshot" in zs:
        ax.bar(x, [zs["qwen7b_zeroshot"].get(c, 0) for c in classes], w,
               color=OI["sky"], label="Qwen2.5-7B zero-shot")
    if "qwen14b_zeroshot" in zs:
        ax.bar(x + w, [zs["qwen14b_zeroshot"].get(c, 0) for c in classes], w,
               color=OI["orange"], label="Qwen2.5-14B-AWQ zero-shot")
    ax.set_xticks(x)
    ax.set_xticklabels([EV_SHORT[c] for c in classes], rotation=25, ha="right")
    ax.set_ylabel("Per-class event F1 (Gold test-233)")
    ax.set_ylim(0, 0.68)
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.01), ncols=3,
              columnspacing=1.2, handlelength=1.6)
    fig.tight_layout(rect=[0, 0, 1, 0.90])
    save(fig, "fig7_per_class_f1")
    return {"classes": classes, "means": [round(m, 4) for m in means]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="逗号分隔：fig6,fig8,...")
    args = ap.parse_args()
    todo = args.only.split(",") if args.only else ["fig6", "fig8", "fig9", "fig10", "fig11", "fig7"]
    checks = {}
    for name in todo:
        fn = {"fig6": fig6, "fig7": fig7, "fig8": fig8, "fig9": fig9,
              "fig10": fig10, "fig11": fig11}.get(name)
        if fn:
            print(f"[{name}]")
            checks[name] = fn()
    (OUT / "figure_checks.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"-> {OUT}/figure_checks.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
