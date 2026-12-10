#!/usr/bin/env bash
# =============================================================================
# batch1_bootstrap.sh — 论文二 OC-TCKE + SS-ELG Batch 1（任务 1+2）引导脚本
#
# 功能（全部幂等，可反复运行）：
#   1. 硬件/磁盘/CUDA/conda 摸底 → notes/hardware.md
#   2. 搜索服务器已有资产（TC-SSSAO 仓库、模型权重、SpaceTransformers、数据集），
#      只读不修改；已有数据用软链接接入 data/raw/，绝不复制大文件
#   3. 选定剩余空间 ≥150GB 的 PROJ_ROOT 并建立目录结构
#   4. 建立/复用 sselg 与 lf 两个 Python 3.10 conda 环境
#   5. 核查 3 个核心模型（仅下载缺失项，优先 ModelScope）
#   6. vLLM 拉起 Qwen2.5-14B-Instruct-AWQ 做 JSON 生成冒烟测试，记录显存/吞吐
#
# 用法：  bash batch1_bootstrap.sh [--skip-vllm] [--skip-env]
# 日志：  $PROJ_ROOT/notes/bootstrap.log（同时输出到终端）
# =============================================================================
set -euo pipefail

SKIP_VLLM=0
SKIP_ENV=0
for arg in "$@"; do
  case "$arg" in
    --skip-vllm) SKIP_VLLM=1 ;;
    --skip-env)  SKIP_ENV=1 ;;
    *) echo "未知参数: $arg"; exit 2 ;;
  esac
done

MIN_FREE_GB=150
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_PROJ_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"   # 默认 songming/sselg
MODELSCOPE_CACHE_NAME="modelscope"

log() { echo "[bootstrap $(date +%H:%M:%S)] $*"; }

# ---------------------------------------------------------------------------
# 0. 选定 PROJ_ROOT（剩余空间 ≥150GB，优先已有默认路径所在盘）
# ---------------------------------------------------------------------------
pick_proj_root() {
  local candidates=("$DEFAULT_PROJ_ROOT" "/data" "$HOME" "${PROJ_ROOT:-$HOME}")
  for c in "${candidates[@]}"; do
    local probe="$c"
    while [[ ! -d "$probe" && "$probe" != "/" ]]; do probe="$(dirname "$probe")"; done
    local avail_gb
    avail_gb=$(df -BG --output=avail "$probe" 2>/dev/null | tail -1 | tr -dc '0-9')
    log "候选根目录 $c （挂载于 $probe）可用空间：${avail_gb}G"
    if [[ -n "$avail_gb" && "$avail_gb" -ge "$MIN_FREE_GB" ]]; then
      echo "$c"; return 0
    fi
  done
  return 1
}

PROJ_ROOT="${PROJ_ROOT:-$(pick_proj_root)}" || { echo "错误：找不到可用空间 ≥${MIN_FREE_GB}GB 的根目录"; exit 1; }
export PROJ_ROOT
MODEL_DIR="${MODEL_DIR:-$PROJ_ROOT/models}"
export MODEL_DIR
LOG_FILE="$PROJ_ROOT/notes/bootstrap.log"
mkdir -p "$PROJ_ROOT/notes"
exec > >(tee -a "$LOG_FILE") 2>&1

log "PROJ_ROOT = $PROJ_ROOT"
log "MODEL_DIR = $MODEL_DIR"

# ---------------------------------------------------------------------------
# 1. 硬件摸底 → notes/hardware.md
# ---------------------------------------------------------------------------
HW="$PROJ_ROOT/notes/hardware.md"
{
  echo "# 硬件与环境摸底（$(date '+%Y-%m-%d %H:%M:%S')）"
  echo; echo '## GPU'; echo '```'; nvidia-smi || echo "nvidia-smi 不可用"; echo '```'
  echo; echo '## CPU'; echo '```'; lscpu | grep -E 'Model name|^CPU\(s\)|Thread|Core|Socket' || true; echo '```'
  echo; echo '## 内存'; echo '```'; free -h; echo '```'
  echo; echo '## 磁盘'; echo '```'; df -h | grep -vE 'tmpfs|loop|udev'; echo '```'
  echo; echo '## CUDA'; echo '```'; (nvcc --version 2>/dev/null | tail -2) || echo "nvcc 不可用"; echo '```'
  echo; echo '## conda 环境'; echo '```'; conda env list 2>/dev/null || echo "conda 不可用"; echo '```'
} > "$HW"
log "硬件信息已写入 $HW"

# ---------------------------------------------------------------------------
# 2. 资产搜索（只读）：TC-SSSAO / 模型 / SpaceTransformers / 数据集
# ---------------------------------------------------------------------------
SEARCH_ROOTS=("${PROJ_ROOT:-}" "/data" "$HOME" "/mnt" "/opt")
FOUND="$PROJ_ROOT/notes/found_assets.txt"
: > "$FOUND"
log "开始资产搜索（只读，根：${SEARCH_ROOTS[*]}）……"
for root in "${SEARCH_ROOTS[@]}"; do
  [[ -d "$root" ]] || continue
  # 目录名匹配：TC-SSSAO / 模型 / SpaceTransformers / 已知数据集
  find "$root" -maxdepth 6 \( -path '*/proc' -o -path '*/sys' \) -prune -o -type d \
    \( -iname 'TC-SSSAO*' -o -iname '*Qwen2.5*' -o -iname '*bge-m3*' \
       -o -iname '*SpaceRoBERTa*' -o -iname '*SpaceSciBERT*' -o -iname '*SpaceBERT*' \
       -o -iname '*SpaceTransformers*' -o -iname 'TraCSS*' -o -iname '*esa-collision*' \
       -o -iname '*kelvins*' -o -iname '*orbital-debris*' -o -iname '*SATCAT*' \
       -o -iname '*DISCOS*' -o -iname '*TLE*' -o -iname 'LLaMA-Factory*' \) \
    -print 2>/dev/null >> "$FOUND" || true
done
sort -u "$FOUND" -o "$FOUND"
log "资产搜索结果（$(wc -l < "$FOUND") 条）→ $FOUND"

# ---------------------------------------------------------------------------
# 3. 目录结构 + 数据软链接（不复制大文件，绝不修改原始数据）
# ---------------------------------------------------------------------------
mkdir -p "$PROJ_ROOT"/{data/{raw,processed},src/{compiler,extract,mapping,shacl_loop},outputs,notes}

link_if_found() {  # link_if_found <目标名> <源路径正则>
  local name="$1" pattern="$2"
  local src
  src=$(grep -iE "$pattern" "$FOUND" | head -1 || true)
  if [[ -n "$src" && ! -e "$PROJ_ROOT/data/raw/$name" ]]; then
    ln -s "$src" "$PROJ_ROOT/data/raw/$name"
    log "软链接 data/raw/$name -> $src"
  fi
}
link_if_found tracss            'TraCSS'
link_if_found esa-collision     'esa-collision|kelvins'
link_if_found orbital-debris-news 'orbital-debris'

# TC-SSSAO 仓库：本地无克隆则 clone（只读使用，严禁修改）
if [[ ! -d "$PROJ_ROOT/TC-SSSAO/.git" ]]; then
  existing=$(grep -iE 'TC-SSSAO' "$FOUND" | head -1 || true)
  if [[ -n "$existing" && -d "$existing" ]]; then
    ln -sfn "$existing" "$PROJ_ROOT/TC-SSSAO"
    log "软链接 TC-SSSAO -> $existing（只读使用）"
  else
    log "本地无 TC-SSSAO，执行 git clone ……"
    git clone --depth 1 https://github.com/R0ut1n3-1227/TC-SSSAO.git "$PROJ_ROOT/TC-SSSAO"
  fi
else
  log "TC-SSSAO 已存在，跳过 clone"
fi

# ---------------------------------------------------------------------------
# 4. conda 环境：sselg（推理+RDF/SHACL+数据处理）与 lf（QLoRA 微调待用）
# ---------------------------------------------------------------------------
if [[ "$SKIP_ENV" -eq 0 ]]; then
  if ! conda env list | grep -qE '^sselg\s'; then
    log "创建 sselg 环境（python 3.10）……"
    conda create -n sselg python=3.10 -y
    conda run -n sselg pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
      vllm rdflib pyshacl pandas pyarrow openpyxl sgp4 skyfield dateparser \
      sentence-transformers faiss-cpu networkx tqdm modelscope
  else
    log "sselg 环境已存在，跳过创建"
  fi

  if ! conda env list | grep -qE '^lf\s'; then
    log "创建 lf 环境并克隆 LLaMA-Factory ……"
    conda create -n lf python=3.10 -y
    if [[ ! -d "$PROJ_ROOT/LLaMA-Factory" ]]; then
      git clone --depth 1 https://github.com/hiyouga/LLaMA-Factory.git "$PROJ_ROOT/LLaMA-Factory"
    fi
    conda run -n lf pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
      -e "$PROJ_ROOT/LLaMA-Factory" bitsandbytes deepspeed || \
      conda run -n lf pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
      -e "$PROJ_ROOT/LLaMA-Factory" bitsandbytes
  else
    log "lf 环境已存在，跳过创建"
  fi
else
  log "--skip-env：跳过 conda 环境步骤"
fi

# ---------------------------------------------------------------------------
# 5. 核心模型核查（仅下载缺失项，优先 ModelScope）
# ---------------------------------------------------------------------------
mkdir -p "$MODEL_DIR"
download_model() {  # download_model <modelscope_id> <本地目录名>
  local ms_id="$1" dir="$2"
  if [[ -d "$MODEL_DIR/$dir" ]] && find "$MODEL_DIR/$dir" -name '*.safetensors' -o -name '*.bin' 2>/dev/null | grep -q .; then
    log "模型已存在：$MODEL_DIR/$dir（跳过下载）"
  else
    log "下载缺失模型：$ms_id -> $MODEL_DIR/$dir"
    conda run -n sselg modelscope download --model "$ms_id" --local_dir "$MODEL_DIR/$dir"
  fi
}
download_model "Qwen/Qwen2.5-7B-Instruct"        "Qwen2.5-7B-Instruct"
download_model "Qwen/Qwen2.5-14B-Instruct-AWQ"   "Qwen2.5-14B-Instruct-AWQ"
download_model "BAAI/bge-m3"                     "bge-m3"

# ---------------------------------------------------------------------------
# 6. vLLM 冒烟测试：Qwen2.5-14B-Instruct-AWQ，JSON 生成 + 显存/吞吐记录
# ---------------------------------------------------------------------------
if [[ "$SKIP_VLLM" -eq 0 ]]; then
  PORT=8000
  log "拉起 vLLM 服务（AWQ, max-model-len 8192, gpu-mem-util 0.90, 端口 $PORT）……"
  nohup conda run -n sselg --no-capture-output \
    vllm serve "$MODEL_DIR/Qwen2.5-14B-Instruct-AWQ" \
      --quantization awq --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --port "$PORT" > "$PROJ_ROOT/outputs/vllm_server.log" 2>&1 &
  VLLM_PID=$!
  log "vLLM PID=$VLLM_PID，等待就绪 ……"
  for i in $(seq 1 120); do
    if curl -sf "http://127.0.0.1:$PORT/v1/models" > /dev/null 2>&1; then break; fi
    sleep 5
  done
  if curl -sf "http://127.0.0.1:$PORT/v1/models" > /dev/null 2>&1; then
    log "vLLM 就绪，发送 JSON 测试请求 ……"
    curl -s "http://127.0.0.1:$PORT/v1/chat/completions" \
      -H 'Content-Type: application/json' \
      -d '{
        "model": "'"$MODEL_DIR/Qwen2.5-14B-Instruct-AWQ"'",
        "messages": [{"role":"user","content":"提取事件并以 JSON 返回：2024年10月，长征六号甲火箭末级在近地轨道解体，产生大量碎片。字段：event_type, time, location, objects。"}],
        "response_format": {"type": "json_object"},
        "max_tokens": 512, "temperature": 0.0
      }' | tee "$PROJ_ROOT/outputs/vllm_smoke_response.json"
    echo
    log "显存占用："; nvidia-smi --query-gpu=memory.used,memory.total --format=csv
    log "vLLM 服务保持后台常驻（端口 $PORT，日志 outputs/vllm_server.log）"
  else
    log "错误：vLLM 服务未在 10 分钟内就绪，请查看 outputs/vllm_server.log"
  fi
else
  log "--skip-vllm：跳过 vLLM 冒烟测试"
fi

log "Batch 1 引导完成。请继续运行："
log "  1) python src/shacl_loop/self_check_tcsssao.py        # 任务 3 本体/规则自检"
log "  2) python scripts/data_inventory.py                   # 任务 4 数据资产盘点"
