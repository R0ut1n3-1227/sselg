#!/usr/bin/env bash
# batch8_gpu_catchup_s42.sh — 主 GPU 会话结束后补跑 seed42（dev raw + s2g + replayD）
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
B=outputs/eval_b8

serve () {
  nohup .venv/bin/vllm serve "$1" --served-model-name "$2" --port 8000 \
      --gpu-memory-utilization 0.85 --max-model-len 8192 \
      > outputs/vllm_$2.log 2>&1 &
  for i in $(seq 1 150); do
    sleep 5
    curl -s http://127.0.0.1:8000/v1/models | grep -q "$2" && { echo "[serve] $2 ready"; return 0; }
  done
  echo "[serve] $2 启动失败"; return 1
}
killvllm () {
  pkill -f "vllm serve" 2>/dev/null; sleep 8
  pkill -9 -f "vllm serve" 2>/dev/null; sleep 4
  nvidia-smi --query-gpu=memory.used --format=csv,noheader
}

killvllm
serve outputs/sft/b7_seed42_merged "qwen7b-s42" || exit 1
echo "[$(date +%H:%M)] s42 补跑 dev-116 raw"
$PY src/eval/run_test233_eval.py --mode qlora_raw --model qwen7b-s42 \
    --split dev --out-base $B --tag dev_s42_raw > $B.dev_s42.log 2>&1 \
  && echo "  dev_s42_raw OK" || echo "  dev_s42_raw FAIL"
echo "[$(date +%H:%M)] s42 补跑 Stage-2 Gold"
$PY src/eval/run_stage2_gold.py --model qwen7b-s42 --seed 42 \
    --out-dir $B/s2g_s42 > $B.s2g_s42.log 2>&1 \
  && echo "  s2g_s42 OK" || echo "  s2g_s42 FAIL"
echo "[$(date +%H:%M)] s42 补跑重放 D"
$PY src/eval/replay_ablation.py --seed 42 --stages D --model qwen7b-s42 \
    --out-base $B > $B.replay_s42_D.log 2>&1 \
  && echo "  replayD_s42 OK" || echo "  replayD_s42 FAIL"
killvllm
echo "[$(date +%H:%M)] s42 补跑完成"
