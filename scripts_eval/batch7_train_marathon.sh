#!/usr/bin/env bash
# batch7_train_marathon.sh — 5 种子 QLoRA 顺序训练，逐种子断点落盘
set -u
cd "$(dirname "$0")/.."
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export RECORD_VRAM=1
for SEED in 42 43 44 45 46; do
  OUT=outputs/sft/b7_seed${SEED}
  MARK=${OUT}/.TRAIN_DONE
  if [ -f "$MARK" ]; then echo "[$(date +%H:%M)] seed${SEED} 已完成，跳过"; continue; fi
  echo "[$(date +%H:%M)] === 启动 seed${SEED} ==="
  .venv/bin/llamafactory-cli train outputs/sft/qlora_b7_seed${SEED}.yaml \
      > outputs/sft/train_b7_seed${SEED}.log 2>&1
  RC=$?
  if [ -f "${OUT}/adapter_model.safetensors" ]; then
    touch "$MARK"
    echo "[$(date +%H:%M)] seed${SEED} 完成 (rc=$RC)，adapter 已存"
  else
    echo "[$(date +%H:%M)] seed${SEED} 失败 (rc=$RC)，无 adapter！日志 outputs/sft/train_b7_seed${SEED}.log"
  fi
done
echo "[$(date +%H:%M)] 马拉松结束"
ls outputs/sft/b7_seed*/adapter_model.safetensors 2>/dev/null | wc -l
