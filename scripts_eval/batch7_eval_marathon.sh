#!/usr/bin/env bash
# batch7_eval_marathon.sh — 训练完成后：编码器 5 种子 → 逐种子合并+vLLM 评测 → seed42 消融
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
B=outputs/eval_b7

echo "[$(date +%H:%M)] === 阶段 1：编码器 4 模型 × 5 种子（Gold dev/test）==="
for SEED in 42 43 44 45 46; do
  $PY src/baselines/train_encoder_baseline.py --seed $SEED --eval-suffix _gold \
      --out-name encoder_gold_results_seed${SEED}.json \
      > outputs/baselines/encoder_gold_seed${SEED}.log 2>&1 \
    && echo "[$(date +%H:%M)] encoder seed${SEED} 完成" \
    || echo "[$(date +%H:%M)] encoder seed${SEED} 失败"
done

serve () {  # $1=merged_path $2=name
  nohup .venv/bin/vllm serve "$1" --served-model-name "$2" --port 8000 \
      --gpu-memory-utilization 0.85 --max-model-len 8192 \
      > outputs/vllm_$2.log 2>&1 &
  for i in $(seq 1 120); do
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

echo "[$(date +%H:%M)] === 阶段 2：逐种子合并 + vLLM 评测 ==="
for SEED in 42 43 44 45 46; do
  AD=outputs/sft/b7_seed${SEED}
  MG=${AD}_merged
  [ -f "${AD}/adapter_model.safetensors" ] || { echo "seed${SEED} 无 adapter，跳过"; continue; }
  if [ ! -f "${MG}/config.json" ]; then
    sed -e "s|adapter_name_or_path: .*|adapter_name_or_path: ${AD}|" \
        -e "s|export_dir: .*|export_dir: ${MG}|" outputs/sft/merge_lora_v2.yaml \
        > outputs/sft/merge_b7_seed${SEED}.yaml
    $PY -m llamafactory.cli export outputs/sft/merge_b7_seed${SEED}.yaml \
        > outputs/sft/merge_b7_seed${SEED}.log 2>&1 \
      || .venv/bin/llamafactory-cli export outputs/sft/merge_b7_seed${SEED}.yaml \
        >> outputs/sft/merge_b7_seed${SEED}.log 2>&1
  fi
  [ -f "${MG}/config.json" ] || { echo "seed${SEED} 合并失败"; continue; }
  killvllm
  serve "$MG" "qwen7b-s${SEED}" || continue
  mkdir -p $B
  $PY src/eval/run_test233_eval.py --mode qlora_raw  --model qwen7b-s${SEED} --out-base $B --tag b7_s${SEED}_raw  > $B.s${SEED}_raw.log 2>&1
  echo "[$(date +%H:%M)] seed${SEED} raw 完成"
  $PY src/eval/run_test233_eval.py --mode qlora_loop --model qwen7b-s${SEED} --out-base $B --tag b7_s${SEED}_loop > $B.s${SEED}_loop.log 2>&1
  echo "[$(date +%H:%M)] seed${SEED} loop 完成"
  if [ "$SEED" = "42" ]; then
    $PY src/eval/run_test233_eval.py --mode oracle_e2a --model qwen7b-s42 --out-base $B --tag b7_s42_e2a > $B.s42_e2a.log 2>&1
    echo "[$(date +%H:%M)] s42 e2a 完成"
    $PY src/eval/run_test233_eval.py --mode qlora_raw --model qwen7b-s42 --use-fewshot --out-base $B --tag b7_s42_fs > $B.s42_fs.log 2>&1
    echo "[$(date +%H:%M)] s42 fs(raw) 完成"
    $PY src/eval/run_test233_eval.py --mode qlora_loop --model qwen7b-s42 --l1-only --out-base $B --tag b7_s42_l1only > $B.s42_l1only.log 2>&1
    echo "[$(date +%H:%M)] s42 l1only 完成"
    $PY src/eval/run_test233_eval.py --mode qlora_loop --model qwen7b-s42 --l1-hard --out-base $B --tag b7_s42_l1hard > $B.s42_l1hard.log 2>&1
    echo "[$(date +%H:%M)] s42 l1hard 完成"
    $PY src/eval/run_test233_eval.py --mode qlora_loop --model qwen7b-s42 --no-link --out-base $B --tag b7_s42_nolink > $B.s42_nolink.log 2>&1
    echo "[$(date +%H:%M)] s42 nolink 完成"
  fi
  killvllm
  # 节省磁盘：非 42 种子评测完即删合并权重（保留 adapter）
  if [ "$SEED" != "42" ]; then rm -rf "$MG"; echo "seed${SEED} 合并权重已删（adapter 保留）"; fi
done
echo "[$(date +%H:%M)] === 评测马拉松结束 ==="
ls $B/ 2>/dev/null
