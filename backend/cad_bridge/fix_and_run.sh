#!/usr/bin/env bash
# ============================================================================
# fix_and_run.sh – install dependencies, then run the bridge.
#
# DEFAULT: uses the smallest model (qwen2.5-coder:1.5b) for fast tests.
#
# To use a larger model (e.g., 7B), override OLLAMA_MODEL:
#   OLLAMA_MODEL=qwen2.5-coder:7b ./fix_and_run.sh "your prompt"
#
# Telemetry will show CPU/memory of the llama process – if it moves,
# the model is working (just slow on larger models).
#
# Rules: 7, 8, 11, 27, 28, 29, 30.
# ============================================================================

set -u

export OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5-coder:1.5b}"
export OLLAMA_TIMEOUT="${OLLAMA_TIMEOUT:-300}"
export PYTHONUNBUFFERED=1

cleanup() {
    echo -e "\nInterrupted – cleaning up..." >&2
    pkill -P $$ 2>/dev/null
    exit 1
}
trap cleanup INT TERM

log_result() {
    local operation="$1" success="$2" detail="$3"
    local ts status
    ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    status="FAILURE"; [ "$success" = "true" ] && status="SUCCESS"
    echo "[$ts] [$status] $operation: $detail" >&2
}

check_and_install_python_deps() {
    echo "Checking Python dependencies (fast)..."
    local missing=()
    for pkg in cadquery requests psutil; do
        if ! pip list --user 2>/dev/null | grep -q "^$pkg "; then
            missing+=("$pkg")
        fi
    done
    if [ ${#missing[@]} -ne 0 ]; then
        echo "Installing missing packages: ${missing[*]}"
        pip install --user "${missing[@]}" || {
            log_result "pip_install" "false" "failed to install ${missing[*]}"
            exit 1
        }
        log_result "pip_install" "true" "installed ${missing[*]}"
    else
        log_result "pip_check" "true" "all Python dependencies found"
    fi
}

setup_ollama() {
    echo "Checking Ollama..."
    if ! command -v ollama &>/dev/null; then
        echo "Ollama not found. Install from https://ollama.com" >&2
        exit 1
    fi
    if ! pgrep -x "ollama" >/dev/null; then
        echo "Starting Ollama..."
        systemctl --user start ollama 2>/dev/null || ollama serve >/dev/null 2>&1 &
        sleep 3
    fi
    if ! ollama list | grep -q "$OLLAMA_MODEL"; then
        echo "Pulling model $OLLAMA_MODEL (this may take a few minutes)..."
        ollama pull "$OLLAMA_MODEL" || {
            log_result "ollama_pull" "false" "model pull failed"
            exit 1
        }
        log_result "ollama_pull" "true" "model pulled"
    else
        log_result "ollama_check" "true" "model $OLLAMA_MODEL available"
    fi
}

run_bridge() {
    echo "Running the bridge with model: $OLLAMA_MODEL"
    echo "If this is slow, try a smaller model (default is 1.5B)."
    echo "To try a larger model, set OLLAMA_MODEL=qwen2.5-coder:7b"
    ./run_progress.sh "$@"
}

main() {
    check_and_install_python_deps
    setup_ollama
    run_bridge "$@"
}

main "$@"
