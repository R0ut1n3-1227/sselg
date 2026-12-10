#!/usr/bin/env bash
# batch7_dashboard.sh — Batch 7 实验进度实时看板（watch 刷新）
cd "$(dirname "$0")/.."
while true; do
  clear
  echo "════════════════ Batch 7 实验进度看板 ════════════════ $(date '+%H:%M:%S')"
  echo
  # GPU
  echo "── GPU ──────────────────────────────────────────────"
  nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu \
             --format=csv,noheader | awk -F', ' '{printf "  显存 %s / %s | 利用率 %s | %s°C\n", $1, $2, $3, $4}'
  echo
  # 5 种子训练
  echo "── Task 1：5 种子 QLoRA 训练 ───────────────────────"
  for S in 42 43 44 45 46; do
    D=outputs/sft/b7_seed$S
    LOG=outputs/sft/train_b7_seed$S.log
    if [ -f "$D/.TRAIN_DONE" ]; then
      LOSS=$(grep -oE '"train_loss": [0-9.]+' $D/trainer_log.jsonl 2>/dev/null | tail -1 | grep -oE "[0-9.]+")
      echo "  seed$S  ✅ 完成 (train_loss=$LOSS)"
    elif [ -f "$LOG" ]; then
      STEP=$(grep -oE '[0-9]+/210' "$LOG" | tail -1)
      IT=$(grep -oE '[0-9.]+s/it' "$LOG" | tail -1)
      LOSS=$(grep -oE "'loss': [0-9.]+" "$LOG" | tail -1 | grep -oE '[0-9.]+')
      echo "  seed$S  ⏳ $STEP  $IT  loss=$LOSS"
    else
      echo "  seed$S  ⏸  排队中"
    fi
  done
  echo
  # 评测阶段
  echo "── Task 1/3：Gold Test-233 评测（训练后自动开始）────"
  for S in 42 43 44 45 46; do
    R=$(ls outputs/eval_b7/b7_s${S}_raw/ssee_*.json 2>/dev/null | wc -l)
    L=$(ls outputs/eval_b7/b7_s${S}_loop/ssee_*.json 2>/dev/null | wc -l)
    [ "$R" -gt 0 -o "$L" -gt 0 ] && echo "  seed$S  raw $R/233 | loop $L/233"
  done
  ls outputs/eval_b7 2>/dev/null | grep -q s42_e2a && \
    echo "  s42 消融: e2a $(ls outputs/eval_b7/b7_s42_e2a/ssee_*.json 2>/dev/null | wc -l)/233"\
         " fs $(ls outputs/eval_b7/b7_s42_fs/ssee_*.json 2>/dev/null | wc -l)/233"\
         " l1only $(ls outputs/eval_b7/b7_s42_l1only/ssee_*.json 2>/dev/null | wc -l)/233"\
         " l1hard $(ls outputs/eval_b7/b7_s42_l1hard/ssee_*.json 2>/dev/null | wc -l)/233"\
         " nolink $(ls outputs/eval_b7/b7_s42_nolink/ssee_*.json 2>/dev/null | wc -l)/233"
  # 编码器
  echo
  echo "── Task 2：编码器 4 模型 × 5 种子 ──────────────────"
  N=$(ls outputs/baselines/encoder_gold_results_seed*.json 2>/dev/null | wc -l)
  echo "  已完成种子数: $N / 5"
  echo
  echo "── 已完成资产 ──────────────────────────────────────"
  echo "  ✅ SFT v2 final (1,114 样本 0 截断, +2 复核因果)"
  echo "  ✅ IAA 标准口径 (宏κ=0.5311 vs 银标 / 0.3404 vs AI)"
  echo "  ✅ E5 抽检工作簿 elg_quality_audit.xlsx"
  echo "  ✅ 论文图 fig6/8/9/10/11 (PDF+PNG) — fig7 待 5 种子"
  echo
  echo "  预计: 每种子 ~2h20m | 5 种子 ~11.5h | 评测 ~5h"
  echo "  按 Ctrl+C 关闭看板（不影响训练）"
  sleep 15
done
