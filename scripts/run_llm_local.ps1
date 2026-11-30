# Start the llama.cpp server locally on Windows WITHOUT Docker (development only).
# In Docker, docker-compose starts the pinned llama.cpp image instead.
#
# 1. Download llama-<version>-bin-win-cpu-x64.zip (version in models.lock -> llama_cpp.version)
#    from https://github.com/ggml-org/llama.cpp/releases and unzip it.
# 2. Download the model:  python scripts/download_model.py
# 3. Run:  .\scripts\run_llm_local.ps1 -LlamaServer C:\path\to\llama-server.exe [-Model comparison]

param(
    [Parameter(Mandatory = $true)][string]$LlamaServer,
    [ValidateSet("primary", "comparison")][string]$Model = "primary"
)

$files = @{ primary = "Qwen3.5-4B-Q4_K_M.gguf"; comparison = "Qwen3.5-9B-Q4_K_M.gguf" }
$modelPath = Join-Path $PSScriptRoot "..\models\llm\$($files[$Model])"
if (-not (Test-Path $modelPath)) { throw "Model not found: $modelPath. Run: python scripts/download_model.py --llm $Model" }

# --host 127.0.0.1 : only reachable from this machine
# -c 8192          : context window (prompt + answer) in tokens
# -np 1            : one request at a time (CPU)
# --reasoning off  : disable Qwen3.5 "thinking" (much faster answers on CPU)
# --metrics        : Prometheus metrics at /metrics (profiling)
& $LlamaServer -m $modelPath --host 127.0.0.1 --port 8080 -c 8192 -np 1 --reasoning off --metrics
