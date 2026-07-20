#!/usr/bin/env bash
# ============================================================================
# prove_ollama_works.sh – test Ollama directly with a tiny prompt.
#
# Purpose: prove Ollama is not silently failing by sending a minimal request.
#
# If this works, the bridge is fine – it's just slow.
# If this fails, Ollama needs to be restarted or reconfigured.
#
# Rules: 8, 11, 28.
# ============================================================================

set -u

# --- Configuration -----------------------------------------------------------
OLLAMA_URL="http://localhost:11434/api/chat"
MODEL="${OLLAMA_MODEL:-qwen2.5-coder:7b}"
TIMEOUT=30

# --- Logging helper ----------------------------------------------------------
log_result() {
    local operation="$1" success="$2" detail="$3"
    local ts status
    ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    status="FAILURE"; [ "$success" = "true" ] && status="SUCCESS"
    echo "[$ts] [$status] $operation: $detail" >&2
}

# --- Check Ollama status -----------------------------------------------------
check_ollama_status() {
    echo "Checking Ollama status..."
    if ! pgrep -x "ollama" >/dev/null; then
        echo "Ollama is not running." >&2
        return 1
    fi
    echo "Ollama is running (PID $(pgrep -x ollama))."
    return 0
}

# --- Check model availability ------------------------------------------------
check_model() {
    echo "Checking if model $MODEL is loaded..."
    if ollama ps | grep -q "$MODEL"; then
        echo "Model $MODEL is currently loaded."
        return 0
    else
        echo "Model $MODEL is not loaded. Trying to load it via a tiny request..."
        return 1
    fi
}

# --- Send a tiny request -----------------------------------------------------
send_tiny_request() {
    echo "Sending a tiny request: 'a dot' (should respond quickly) ..."
    local payload='{"model":"'"$MODEL"'","messages":[{"role":"user","content":"a dot"}],"stream":false,"options":{"num_predict":10}}'
    local response_file=$(mktemp)
    local start_time=$(date +%s)
    curl -s -X POST "$OLLAMA_URL" \
        -H "Content-Type: application/json" \
        -d "$payload" \
        --max-time "$TIMEOUT" \
        -o "$response_file" \
        -w "%{http_code}" > /tmp/ollama_http_code.txt 2>/dev/null &
    local curl_pid=$!
    # Show progress while waiting
    local elapsed=0
    while kill -0 $curl_pid 2>/dev/null; do
        sleep 1
        elapsed=$((elapsed + 1))
        echo -ne "Waiting for response... ${elapsed}s\r"
    done
    echo ""
    local http_code=$(cat /tmp/ollama_http_code.txt 2>/dev/null || echo "000")
    if [ "$http_code" = "200" ]; then
        echo "Ollama responded successfully (HTTP 200)."
        echo "Response (first 200 chars):"
        head -c 200 "$response_file"
        echo ""
        log_result "tiny_request" "true" "Ollama responded with HTTP $http_code"
        rm -f "$response_file" /tmp/ollama_http_code.txt
        return 0
    else
        echo "Ollama returned HTTP $http_code. Check the response:"
        cat "$response_file"
        log_result "tiny_request" "false" "Ollama returned HTTP $http_code"
        rm -f "$response_file" /tmp/ollama_http_code.txt
        return 1
    fi
}

# --- Main --------------------------------------------------------------------
main() {
    check_ollama_status || exit 1
    check_model || echo "Model not loaded; will load it via the request."
    send_tiny_request
    if [ $? -eq 0 ]; then
        echo "SUCCESS: Ollama is working correctly."
        echo "The bridge is likely just slow on the 7B model. Consider using a smaller model."
        exit 0
    else
        echo "FAILURE: Ollama did not respond correctly."
        echo "Try restarting Ollama: systemctl --user restart ollama"
        echo "Then run this script again."
        exit 1
    fi
}

main "$@"
