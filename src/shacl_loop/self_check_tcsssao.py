#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
self_check_tcsssao.py — TC-SSSAO 本体 + 41 个 SHACL Shape 固定点自检（只读）

论文二 OC-TCKE + SS-ELG 服务器实验 Batch 1 / 任务 3。
只读保证：绝不写入 TC-SSSAO/ 下任何文件；结果仅写入 $PROJ_ROOT/outputs/self_check/。

运行两种配置（与官方 API 对齐，见 scripts/utils/shacl_utils.py）：
  A. 仓库基准口径：仅 rules/tc_sssao_rules.ttl，诊断入口
     （官方 scripts/report/generate_shacl_report.py 对 test_positive 的口径，
       预期 conforms=True；官方注释：legacy fixtures 是部分模式契约，
       正例省略了 spatial pair，故不能走正式 preflight 入口）；
  B. 任务 3 规定口径：rules + 5 个辅助约束文件作为 extra_shacl_graphs，
     先尝试正式入口 shacl_validate_fixed_point（内含 P1-P29 preflight），
     被 preflight 拒绝时回退 validate_diagnostic_graph_fixed_point 并注明。

输出：总三元组数、收敛轮数、additions_per_round、conforms、违规明细
（sh:sourceShape / sh:focusNode / sh:message）+ pyshacl 原始报告文本。

用法：  python self_check_tcsssao.py [--proj-root PATH] [--max-iter 10]
退出码：0 = 基准口径 conforms=True；1 = 否则；2 = 资产缺失。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

EXPECTED_SHAPE_COUNT = 41
AUX_SHACL_FILES = [
    "rules/tc_sssao_spatial_pair_shape.ttl",
    "rules/tc_sssao_causal_assertion_integrity.ttl",
    "rules/tc_sssao_state_transition_integrity.ttl",
    "rules/tc_sssao_stable_iri_shape.ttl",
    "rules/tc_sssao_severity_rank_shape.ttl",
]
ONTOLOGY_FILE = "ontology/tc_sssao.owl"
RULES_FILE = "rules/tc_sssao_rules.ttl"
RULE_CONFIG_FILE = "rules/tc_sssao_rule_config.ttl"
TEST_POSITIVE_FILE = "rules/tc_sssao_test_positive.ttl"
PREFLIGHT_FILE = "scripts/validate/check_rule_input_preflight.py"


def log(msg: str) -> None:
    print(f"[self-check] {msg}", flush=True)


def count_shapes(graph):
    from rdflib import Namespace, RDF
    SH = Namespace("http://www.w3.org/ns/shacl#")
    node_shapes = set(graph.subjects(RDF.type, SH.NodeShape))
    prop_shapes = set(graph.subjects(RDF.type, SH.PropertyShape))
    node_shapes |= set(graph.subjects(SH.targetClass, None))
    return node_shapes, prop_shapes


def extract_violations(report_graph, report_text, limit=200):
    from rdflib import Namespace, RDF
    SH = Namespace("http://www.w3.org/ns/shacl#")
    rows = []
    for res in report_graph.subjects(RDF.type, SH.ValidationResult):
        def all_str(pred):
            return [str(v) for v in report_graph.objects(res, pred)]
        rows.append({
            "focusNode": (all_str(SH.focusNode) or [None])[0],
            "sourceShape": (all_str(SH.sourceShape) or [None])[0],
            "sourceConstraintComponent": (all_str(SH.sourceConstraintComponent) or [None])[0],
            "severity": (all_str(SH.severity) or [None])[0],
            "message": (all_str(SH.message) or [None])[0],
            "detail": (all_str(SH.detail) or [None])[0],
        })
        if len(rows) >= limit:
            break
    return rows


def run_fixed_point(shacl_utils, data_graph, extra, max_iter, prefer_formal, label):
    """返回固定点结果 dict；正式入口被拒时回退诊断入口并记录。"""
    out = {"label": label, "entry": None, "notes": []}
    extra = extra or None
    try:
        if not prefer_formal:
            raise RuntimeError("按仓库基准口径直接使用诊断入口")
        log(f"[{label}] 调用 shacl_validate_fixed_point（正式入口，含 P1-P29 preflight）……")
        res = shacl_utils.shacl_validate_fixed_point(data_graph, max_iter=max_iter,
                                                     extra_shacl_graphs=extra)
        out["entry"] = "shacl_validate_fixed_point（正式入口）"
    except Exception as e:  # noqa: BLE001
        note = f"正式入口不可用/被拒绝（{type(e).__name__}: {e}）→ 回退 validate_diagnostic_graph_fixed_point()"
        log(f"[{label}] {note}")
        out["notes"].append(note)
        res = shacl_utils.validate_diagnostic_graph_fixed_point(data_graph, max_iter=max_iter,
                                                                extra_shacl_graphs=extra)
        out["entry"] = "validate_diagnostic_graph_fixed_point（诊断入口）"
    conforms, report_graph, report_text, final_graph, iterations, additions = res
    out.update({
        "conforms": bool(conforms),
        "iterations": iterations,
        "additions_per_round": additions,
        "final_triples": len(final_graph),
        "violations": extract_violations(report_graph, report_text),
        "report_text": str(report_text),
    })
    log(f"[{label}] entry={out['entry']}")
    log(f"[{label}] iterations={iterations}, additions_per_round={additions}, "
        f"final_triples={len(final_graph)}, conforms={conforms}, violations={len(out['violations'])}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="TC-SSSAO 本体与 41 SHACL Shape 固定点自检（只读）")
    ap.add_argument("--proj-root", default=os.environ.get(
        "PROJ_ROOT", str(Path(__file__).resolve().parents[2])))
    ap.add_argument("--max-iter", type=int, default=10)
    args = ap.parse_args()

    proj_root = Path(args.proj_root).resolve()
    repo_root = (proj_root / "TC-SSSAO").resolve()
    out_dir = proj_root / "outputs" / "self_check"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "self_check_result.json"

    report = {"proj_root": str(proj_root), "repo_root": str(repo_root),
              "preflight_found": None, "shape_counts": {}, "shape_total": None,
              "load": {}, "runs": {}, "notes": []}

    try:
        import rdflib, pyshacl, owlrl  # noqa: F401
    except ImportError as e:
        log(f"缺少依赖：{e}（sselg 环境：pip install rdflib==7.6.0 pyshacl==0.40.0 owlrl==7.6.2）")
        return 2
    from rdflib import Graph

    if not repo_root.exists():
        log(f"TC-SSSAO 仓库不存在：{repo_root}")
        return 2
    sys.path.insert(0, repo_root.as_posix())
    from scripts.utils import shacl_utils  # noqa: E402

    report["preflight_found"] = (repo_root / PREFLIGHT_FILE).exists()
    log(f"check_rule_input_preflight.py：{'存在' if report['preflight_found'] else '不存在'}")

    # ---------- 加载与 Shape 计数 ----------
    for rel in [ONTOLOGY_FILE, RULES_FILE, RULE_CONFIG_FILE, TEST_POSITIVE_FILE] + AUX_SHACL_FILES:
        p = repo_root / rel
        if not p.exists():
            log(f"缺失文件：{rel}")
            report["load"][rel] = "MISSING"
            out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
            return 2
        fmt = "xml" if p.suffix == ".owl" else "turtle"
        report["load"][rel] = len(Graph().parse(p.as_posix(), format=fmt))
        log(f"加载 {rel}: {report['load'][rel]} 三元组")

    total_ns = total_ps = 0
    for rel in [RULES_FILE] + AUX_SHACL_FILES:
        ns, ps = count_shapes(Graph().parse((repo_root / rel).as_posix(), format="turtle"))
        report["shape_counts"][rel] = {"NodeShape": len(ns), "PropertyShape": len(ps)}
        total_ns += len(ns); total_ps += len(ps)
    report["shape_total"] = total_ns + total_ps
    log(f"Shape 计数：NodeShape={total_ns}, PropertyShape={total_ps}, 合计={report['shape_total']}（预期 {EXPECTED_SHAPE_COUNT}）")
    if report["shape_total"] != EXPECTED_SHAPE_COUNT:
        report["notes"].append(f"Shape 总数 {report['shape_total']} != 预期 {EXPECTED_SHAPE_COUNT}")

    # ---------- 输入 ----------
    def fresh_data():
        return Graph().parse((repo_root / TEST_POSITIVE_FILE).as_posix(), format="turtle")
    aux_graphs = [Graph().parse((repo_root / rel).as_posix(), format="turtle") for rel in AUX_SHACL_FILES]
    base_triples = len(fresh_data())
    log(f"data_graph（test_positive）: {base_triples} 三元组")

    # ---------- 运行 A：仓库基准口径（仅 rules，诊断入口） ----------
    report["runs"]["A_rules_only_canonical"] = run_fixed_point(
        shacl_utils, fresh_data(), None, args.max_iter,
        prefer_formal=False, label="A:仅rules·仓库基准")

    # ---------- 运行 B：任务 3 口径（rules + 5 辅助 shape，先试正式入口） ----------
    report["runs"]["B_rules_plus_5aux_task_spec"] = run_fixed_point(
        shacl_utils, fresh_data(), aux_graphs, args.max_iter,
        prefer_formal=report["preflight_found"], label="B:rules+5aux·任务口径")

    report["base_triples"] = base_triples
    report["conforms_canonical"] = report["runs"]["A_rules_only_canonical"]["conforms"]
    report["conforms_task_spec"] = report["runs"]["B_rules_plus_5aux_task_spec"]["conforms"]

    log("===== 自检汇总 =====")
    log(f"  preflight_found:        {report['preflight_found']}")
    log(f"  shape_total:            {report['shape_total']}（预期 {EXPECTED_SHAPE_COUNT}）")
    log(f"  base_triples:           {base_triples}")
    for key, r in report["runs"].items():
        log(f"  [{key}] entry={r['entry']}")
        log(f"      iterations={r['iterations']}, additions={r['additions_per_round']}, "
            f"final_triples={r['final_triples']}, conforms={r['conforms']}, violations={len(r['violations'])}")
        for v in r["violations"][:20]:
            log(f"      违规: shape={v['sourceShape']} focus={v['focusNode']} msg={v['message'] or v['detail']}")
    for n in report["notes"]:
        log(f"  NOTE: {n}")

    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    log(f"完整结果已写入 {out_path}")
    return 0 if report["conforms_canonical"] else 1


if __name__ == "__main__":
    sys.exit(main())
