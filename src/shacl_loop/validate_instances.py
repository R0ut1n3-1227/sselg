#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validate_instances.py — 实例图验证驱动（preflight + 41 shapes 固定点）

对单个/批量 Turtle 实例图执行：
  1. 正式入口 shacl_validate_fixed_point（内含 P1-P29 preflight；被拒时记录 P 码）；
  2. 诊断入口 validate_diagnostic_graph_fixed_point（总是执行，收集违规明细）；
  3. 统计：VPT（每图违规数）、按 sourceShape 的 Top-N、R1-R18/B1-B5 派生谓词触发量
     （TRACKED_PREDICATES 增量 + 派生状态类实例数）。

供 Batch 2 任务 4（A/B 试点）与任务 5（Kelvins B3）复用。
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2] / "TC-SSSAO"
sys.path.insert(0, str(REPO_ROOT))

from rdflib import Graph, URIRef  # noqa: E402
from rdflib.namespace import RDF, SH  # noqa: E402
from scripts.utils import shacl_utils  # noqa: E402

TCNS = "https://w3id.org/tc-sssao#"
P_CODE_RE = re.compile(r"\bP\d{1,2}\b")

# 5 个辅助约束文件（10 个 shape）：正式/诊断入口默认只加载 tc_sssao_rules.ttl（31 shapes），
# 必须显式 extra_shacl_graphs 才是完整的 41-shape 验证。
AUX_SHAPE_FILES = [
    "tc_sssao_spatial_pair_shape.ttl",
    "tc_sssao_causal_assertion_integrity.ttl",
    "tc_sssao_state_transition_integrity.ttl",
    "tc_sssao_stable_iri_shape.ttl",
    "tc_sssao_severity_rank_shape.ttl",
]
_AUX_GRAPHS = None


def aux_graphs() -> list[Graph]:
    """惰性加载 5 个辅助约束图（每进程一次）。"""
    global _AUX_GRAPHS
    if _AUX_GRAPHS is None:
        rules_dir = Path(shacl_utils.RULES.as_uri().replace("file://", "")).parent
        _AUX_GRAPHS = []
        for name in AUX_SHAPE_FILES:
            g = Graph()
            g.parse((rules_dir / name).as_posix(), format="turtle")
            _AUX_GRAPHS.append(g)
    return _AUX_GRAPHS


_MSG_MAP = None


def _message_map() -> dict:
    """sh:message 文本 -> 所属 NodeShape 名（解决 property shape 空白节点不可读问题）。"""
    global _MSG_MAP
    if _MSG_MAP is None:
        g = Graph()
        g.parse(shacl_utils.RULES.as_uri(), format="turtle")
        for aux in aux_graphs():
            for t in aux:
                g.add(t)
        m = {}
        for ns in set(g.subjects(RDF.type, SH.NodeShape)):
            name = _shape_name(ns)
            for msg in g.objects(ns, SH.message):
                m.setdefault(str(msg), name)
            for ps in g.objects(ns, SH.property):
                for msg in g.objects(ps, SH.message):
                    m.setdefault(str(msg), name)
        _MSG_MAP = m
    return _MSG_MAP


def _shape_name(u) -> str:
    if u is None:
        return "(unknown)"
    return str(u).split("#")[-1].split("/")[-1]


def validate_one(data_graph: Graph, max_iter: int = 10, prefer_formal_only: bool = False) -> dict:
    """验证单个实例图，返回结构化结果。

    prefer_formal_only=True 时：正式入口通过后直接复用其报告/终图（不再跑诊断入口），
    适用于构造数据（如 Kelvins 映射）的批量验证，省一半固定点开销。
    """
    out = {"triples_in": len(data_graph)}

    # 1) 正式入口（preflight P1-P29 + 41 shapes）
    formal_res = None
    try:
        formal_res = shacl_utils.shacl_validate_fixed_point(
            data_graph, max_iter=max_iter, extra_shacl_graphs=aux_graphs())
        conforms_f, _, _, _, iters_f, adds_f = formal_res
        out["formal"] = {"ran": True, "conforms": bool(conforms_f),
                         "iterations": iters_f, "additions_per_round": list(adds_f)}
    except Exception as e:  # noqa: BLE001
        out["formal"] = {"ran": False, "error_type": type(e).__name__,
                         "error": str(e)[:600],
                         "p_codes": sorted(set(P_CODE_RE.findall(str(e))))}

    # 2) 取报告来源：正式结果复用 or 诊断入口
    if formal_res is not None and prefer_formal_only:
        conforms, report_graph, _rt, final_graph, iterations, additions = formal_res
        out["report_source"] = "formal"
    else:
        g2 = Graph()
        for t in data_graph:
            g2.add(t)
        # 注意：若正式入口成功，data_graph 已被并入本体+配置（fixed-point 在第 1 轮合并）。
        # 诊断入口的 _fixed_point 自身还会再合并一次（幂等：同构三元组不重复计数），可接受。
        conforms, report_graph, _rt, final_graph, iterations, additions = \
            shacl_utils.validate_diagnostic_graph_fixed_point(
                g2, max_iter=max_iter, extra_shacl_graphs=aux_graphs())
        out["report_source"] = "diagnostic"
    out["diagnostic"] = {"conforms": bool(conforms), "iterations": iterations,
                         "additions_per_round": list(additions)}

    # 3) 违规明细（空白节点 property shape 经 sh:message 反查所属 NodeShape）
    msg_map = _message_map()
    viol = Counter()
    sev = Counter()
    details = []
    n_results = 0
    for vr in report_graph.subjects(RDF.type, SH.ValidationResult):
        n_results += 1
        shape = next(iter(report_graph.objects(vr, SH.sourceShape)), None)
        name = None
        if isinstance(shape, URIRef):
            name = _shape_name(shape)
        else:
            msg = next(iter(report_graph.objects(vr, SH.resultMessage)), None)
            if msg is not None:
                name = msg_map.get(str(msg))
            if name is None:
                path = next(iter(report_graph.objects(vr, SH.resultPath)), None)
                name = f"PropertyShape[{_shape_name(path)}]" if path else "(unknown)"
        viol[name] += 1
        s = next(iter(report_graph.objects(vr, SH.resultSeverity)), None)
        sev[_shape_name(s)] += 1
        focus = next(iter(report_graph.objects(vr, SH.focusNode)), None)
        msg_txt = next(iter(report_graph.objects(vr, SH.resultMessage)), None)
        path = next(iter(report_graph.objects(vr, SH.resultPath)), None)
        val = next(iter(report_graph.objects(vr, SH.value)), None)
        details.append({
            "shape": name,
            "focus": str(focus) if focus else None,
            "message": str(msg_txt)[:300] if msg_txt else None,
            "path": _shape_name(path) if path else None,
            "value": str(val)[:120] if val is not None else None,
            "severity": _shape_name(s),
        })
    out["violation_details"] = details
    out["n_validation_results"] = n_results
    out["violations_by_shape"] = dict(viol.most_common())
    out["results_by_severity"] = dict(sev.most_common())

    # 4) 规则触发：TRACKED_PREDICATES 增量 + 派生状态类
    def count_tracked(g):
        c = Counter()
        for p in shacl_utils.TRACKED_PREDICATES:
            c[str(p).split("#")[-1]] = len(list(g.triples((None, p, None))))
        return c
    before = count_tracked(data_graph)  # 输入图（若正式入口已跑过则含派生，增量可能为 0——用诊断入口的 final 对比更稳）
    after = count_tracked(final_graph)
    out["rule_tracked_predicates_final"] = dict(after)
    out["rule_tracked_predicates_delta_vs_input"] = {k: after[k] - before.get(k, 0) for k in after}
    state_counts = Counter()
    for sc in shacl_utils.DERIVED_STATE_CLASSES:
        n = len(list(final_graph.triples((None, RDF.type, sc))))
        if n:
            state_counts[str(sc).split("#")[-1]] = n
    out["derived_state_instances"] = dict(state_counts)
    out["triples_final"] = len(final_graph)
    return out


def validate_file(path: Path, max_iter: int = 10) -> dict:
    g = Graph().parse(path.as_posix(), format="turtle")
    res = validate_one(g, max_iter=max_iter)
    res["file"] = str(path)
    return res


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", help="Turtle 实例图文件")
    ap.add_argument("--out", help="汇总 JSON 输出路径")
    ap.add_argument("--max-iter", type=int, default=10)
    args = ap.parse_args()
    results = []
    for f in args.files:
        r = validate_file(Path(f), max_iter=args.max_iter)
        results.append(r)
        d = r["diagnostic"]
        print(f"[validate] {Path(f).name}: in={r['triples_in']} 违规={r['n_validation_results']} "
              f"conforms={d['conforms']} iters={d['iterations']} formal={'PASS' if r['formal'].get('ran') else 'REFUSED:' + ','.join(r['formal'].get('p_codes', []))}")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[validate] 汇总 -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
