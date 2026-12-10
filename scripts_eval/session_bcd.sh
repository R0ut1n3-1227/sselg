#!/usr/bin/env bash
# session_bcd.sh — Batch 6.5 Session B/C/D：切模型 + 基线推理（Session A 完成后手动依次执行）
# 用法: bash scripts_eval/session_bcd.sh <B|C|D>
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python

serve () {  # $1=model_path $2=served_name $3=util $4=maxlen
  echo "[serve] $2 <- $1 (util=$3 len=$4)"
  nohup .venv/bin/vllm serve "$1" --served-model-name "$2" --port 8000 \
      --gpu-memory-utilization "$3" --max-model-len "$4" \
      --disable-log-requests > outputs/vllm_$2.log 2>&1 &
  echo $! > outputs/vllm_$2.pid
  for i in $(seq 1 120); do
    sleep 5
    if curl -s http://127.0.0.1:8000/v1/models | grep -q "$2"; then echo "[serve] $2 ready (${i}x5s)"; return 0; fi
  done
  echo "[serve] $2 FAILED to come up"; tail -20 outputs/vllm_$2.log; return 1
}

killvllm () {
  pkill -f "vllm serve" || true
  for i in $(seq 1 24); do sleep 5; pgrep -f "vllm serve" >/dev/null || break; done
  pkill -9 -f "vllm serve" 2>/dev/null || true
  sleep 5
  nvidia-smi --query-gpu=memory.used --format=csv,noheader
}

case "${1}" in
B)  # v1 merged: 仅补 E2a 消融行
  killvllm
  serve outputs/sft/qwen7b_qlora_merged qwen7b-v1 0.85 8192
  $PY src/eval/run_test233_eval.py --mode oracle_e2a --model qwen7b-v1 \
      --out-base outputs/eval_7b_v2 --tag v1_e2a
  ;;
C)  # 14B-AWQ: 零样本 / 3-shot / NL-Schema / E2a
  killvllm
  serve models/Qwen2.5-14B-Instruct-AWQ qwen14b 0.90 8192
  B=outputs/baselines_test233
  $PY src/eval/run_test233_eval.py --mode zeroshot --model qwen14b --out-base $B --tag 14b_zs
  $PY src/eval/run_test233_eval.py --mode zeroshot --model qwen14b --use-fewshot --out-base $B --tag 14b_fs
  $PY src/eval/run_test233_eval.py --mode zeroshot --model qwen14b --nl-schema --out-base $B --tag 14b_nl
  $PY src/eval/run_test233_eval.py --mode oracle_e2a --model qwen14b --out-base $B --tag 14b_e2a
  ;;
D)  # Llama-3.1-8B: 零样本 / 3-shot / E2a
  killvllm
  serve models/llama31/Meta-Llama-3.1-8B-Instruct llama31 0.85 8192
  B=outputs/baselines_test233
  $PY src/eval/run_test233_eval.py --mode zeroshot --model llama31 --out-base $B --tag llama_zs
  $PY src/eval/run_test233_eval.py --mode zeroshot --model llama31 --use-fewshot --out-base $B --tag llama_fs
  $PY src/eval/run_test233_eval.py --mode oracle_e2a --model llama31 --out-base $B --tag llama_e2a
  ;;
*) echo "usage: bash $0 B|C|D"; exit 1;;
esac
echo "[session $1] DONE $(date +%H:%M)"
