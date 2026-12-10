# OC-TCKE & SS-ELG

面向空间安全的**本体约束时序–因果知识抽取**（Ontology-Constrained Temporal–Causal Knowledge Extraction, **OC-TCKE**）与**事件逻辑图谱构建**（Event Logic Graph, **SS-ELG**）研究代码库。

本仓库支撑论文二《Ontology-Constrained Temporal–Causal Knowledge Extraction and Event Logic Graph Construction for Space Security》的全部实验：从 ODQN 语料抽取结构化事件/实体/因果断言，经 SHACL 闭环修复编译为 RDF，再物化为事理图谱并做质量审计与两级因果诊断。

## 核心概念

- **OC-TCKE**：以领域本体（TBox）为硬约束的信息抽取管线——Schema 编译注入、SHACL 验证闭环（LLM 修复）、时间证据约束降级（条件 B）、区间偏序时序推理（R9）。
- **SS-ELG**：从抽取结果物化的事理图谱（节点=事件，边=E_seq/E_pos/E_inh/E_state，全部可溯源至来源段落），支持事理边溯源审计与图谱质量抽检。

## 目录结构

```
├── src/                  # 全部源码
│   ├── extract/          # 事件/实体/因果抽取与提示词
│   ├── mapping/          # JSON -> RDF 编译（含双属性对齐）
│   ├── shacl_loop/       # SHACL 验证 + LLM 修复闭环
│   ├── linking/          # 共指/对象链接
│   ├── eval/             # 评测器（evaluate_ie_v2）、重放消融、时间审计、
│   │                     # 论文图表、verify_paper_tables.py（终版四表校验入口）
│   ├── elg/              # SS-ELG 图谱构建与溯源
│   ├── train/            # 编码器基线训练
│   ├── baselines/        # 14B/Llama 零样本与 few-shot 基线
│   ├── validation/       # TLE/SGP4 真实性与合规验证
│   ├── compiler/         # 本体/Schema 编译
│   └── data/             # 语料预处理
├── scripts/              # 数据盘点等通用脚本
├── scripts_eval/         # 分批实验马拉松/监视脚本（batch6~9.5）
├── data/                 # 语料与 SFT 数据（raw 不入库，见 .gitignore）
├── outputs/              # 全部实验产物（大体积目录不入库，白名单见 .gitignore）
│   ├── frozen_v1/        # 冻结金标 v1（本地保留；仅说明类 JSON 入库）
│   ├── gold_v1_1/        # 修正版金标 v1.1（同上）
│   ├── elg/              # SS-ELG 图谱（graphml + 溯源 + 抽检包）
│   ├── paper_figures/    # 论文 fig6–fig11（PDF + 300dpi PNG）
│   └── b9_5/             # Batch 9.5 终版校验 JSON（白名单入库）
├── TC-SSSAO/             # 独立子项目（单独版本控制，见下）
├── requirements.txt      # 全量锁定依赖（Python 3.10）
└── .gitignore
```

历史实验的 `outputs/compiler/compiled_schema*.py` 保存了送入模型的代码式提示文本，其中部分类说明的缩进不符合 Python 语法。复核历史提示时按文本读取。

## 环境安装

```bash
python3.10 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

- GPU 栈：`torch 2.7.0` + `vllm 0.9.2`（CUDA 12.x）；QLoRA 微调经 `llamafactory`（pinned commit `ca75f1e`，自公共 GitHub 安装，requirements 已含）。
- 本地需另备基座模型（如 Qwen2.5-7B / 14B-AWQ、Llama-3.1-8B）于 `models/`（不入库）。

## 公开数据源（自行获取，均不入库）

| 来源 | 用途 | 获取 |
|---|---|---|
| ODQN（Orbital Debris Quarterly News, NASA ODPO） | 主语料（ssee 段落级事件抽取） | <https://orbitaldebris.jsc.nasa.gov/quarterly-news/> |
| CelesTrak SATCAT | 卫星/碎片编目事实 | <https://celestrak.org/satcat/> |
| Space-Track.org | TLE 轨道根数（ISS 机动检测等） | <https://www.space-track.org>（需免费注册） |
| ESA Kelvins 挑战赛 | 碎片环境表格数据（fig10 热力图） | <https://kelvins.esa.int> |

## 复现入口

1. **终版论文四表校验**（纯 CPU、分钟级、零训练零服务）：
   ```bash
   python3 src/eval/verify_paper_tables.py
   ```
   完整实验工作区需备齐内部金标、逐种子预测及重放产物，才能运行此命令。克隆仓库后可直接查看已归档的四表 JSON。在完整工作区，脚本读取既有预测及结果 JSON 重算或汇总表 1–4 并执行全部硬断言（分母闭合、F1 公式、跨源一致、固定分母锚定），输出 `outputs/b9_5/paper_tables_verified.json`。
2. 语料编译 → 抽取 → SHACL 闭环 → 评测的完整管线入口见 `scripts_eval/` 各马拉松脚本（batch7_eval_marathon.sh 等，按批次组织）。
3. 图谱构建与溯源审计：`src/elg/`（`build_sselg.py` 等），产物示例在 `outputs/elg/`（ss_elg_v1.graphml，175/175 边精确溯源）。

## 说明

- **TC-SSSAO/** 为独立的前期研究代码库，不在本仓库版本控制内，如需复现请另行获取；本仓库仅通过数据接口与之协作。
- **模型权重**：最终 LoRA adapter 与合并权重体量大且含第三方模型衍生权重，不入库；训练配置（YAML）保留在 `outputs/sft/`（本地）。
- **金标数据**：`outputs/frozen_v1/`、`outputs/gold_v1_1/` 的金标本体（JSONL）为研究内部资产不入库，仅 changelog/仲裁说明类 JSON 白名单入库。
