#!/usr/bin/env bash
# batch8_gpu_session.sh — Batch 8 GPU 会话：5 种子(dev raw + Stage-2 Gold + 重放D) + 14B/Llama Stage-2
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
B=outputs/eval_b8

serve () {  # $1=path $2=name
  nohup .venv/bin/vllm serve "$1" --served-model-name "$2" --port 8000 \
      --gpu-memory-utilization 0.85 --max-model-len 8192 \
      > outputs/vllm_$2.log 2>&1 &
  for i in $(seq 1 150); do
    sleep 5
    curl -s http://127.0.0.1:8000/v1/models | grep -q "$2" && { echo "[serve] $2 ready"; return 0; }
  done
  echo "[serve] $2 启动失败"; tail -5 outputs/vllm_$2.log; return 1
}
killvllm () {
  pkill -f "vllm serve" 2>/dev/null; sleep 8
  pkill -9 -f "vllm serve" 2>/dev/null; sleep 4
  nvidia-smi --query-gpu=memory.used --format=csv,noheader
}

echo "[$(date +%H:%M)] === Batch 8 GPU 会话开始 ==="
for S in 42 43 44 45 46; do
  MG=outputs/sft/b7_seed${S}_merged
  [ -f "${MG}/config.json" ] || { echo "seed$S 无合并权重，跳过"; continue; }
  killvllm
  serve "$MG" "qwen7b-s${S}" || continue
  echo "[$(date +%H:%M)] seed$S dev-116 raw 推理"
  $PY src/eval/run_test233_eval.py --mode qlora_raw --model qwen7b-s${S} \
      --split dev --out-base $B --tag dev_s${S}_raw > $B.dev_s${S}.log 2>&1 \
    && echo "  dev_s${S}_raw OK" || echo "  dev_s${S}_raw FAIL"
  echo "[$(date +%H:%M)] seed$S Stage-2 Gold 判别"
  $PY src/eval/run_stage2_gold.py --model qwen7b-s${S} --seed $S \
      --out-dir $B/s2g_s${S} > $B.s2g_s${S}.log 2>&1 \
    && echo "  s2g_s${S} OK" || echo "  s2g_s${S} FAIL"
  echo "[$(date +%H:%M)] seed$S 重放 D（L2 关裁剪）"
  $PY src/eval/replay_ablation.py --seed $S --stages D --model qwen7b-s${S} \
      --out-base $B > $B.replay_s${S}_D.log 2>&1 \
    && echo "  replayD_s${S} OK" || echo "  replayD_s${S} FAIL"
done

killvllm
echo "[$(date +%H:%M)] 14B Stage-2 Gold"
serve models/Qwen2.5-14B-Instruct-AWQ "qwen14b" || true
$PY src/eval/run_stage2_gold.py --model qwen14b --seed 42 --out-dir $B/s2g_14b > $B.s2g_14b.log 2>&1 \
  && echo "  s2g_14b OK" || echo "  s2g_14b FAIL"
killvllm
echo "[$(date +%H:%M)] Llama Stage-2 Gold"
serve models/llama31/Meta-Llama-3.1-8B-Instruct "llama31" || true
$PY src/eval/run_stage2_gold.py --model llama31 --seed 42 --out-dir $B/s2g_llama > $B.s2g_llama.log 2>&1 \
  && echo "  s2g_llama OK" || echo "  s2g_llama FAIL"
killvllm
echo "[$(date +%H:%M)] === Batch 8 GPU 会话结束 ==="
