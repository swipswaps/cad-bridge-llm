#!/usr/bin/env bash
# ============================================================================
# prove_ollama_works_v2.sh – test Ollama with a tiny prompt and show logs.
#
# Sends a minimal request ("a dot") and prints Ollama logs in real time.
# If logs show 'eval' and 'predict' tokens, the model is making progress.
#
# Rules: 8, 11, 28.
# ============================================================================

set -u

OLLAMA_URL="http://localhost:11434/api/chat"
MODEL="${OLLAMA_MODEL:-qwen2.5-coder:7b}"
TIMEOUT=30

# --- Function to start log tailing in background -----------------------------
start_log_tailing() {
    # Try to read from ~/.ollama/logs/server.log first (no sudo)
    if [ -f "$HOME/.ollama/logs/server.log" ]; then
        tail -f "$HOME/.ollama/logs/server.log" &
        LOG_PID=$!
        echo "Tailing local log file: $HOME/.ollama/logs/server.log"
        return 0
    fi
    # Fallback to journalctl (requires sudo)
    if command -v journalctl &>/dev/null; then
        sudo journalctl -u ollama -f &
        LOG_PID=$!
        echo "Tailing systemd journal (sudo journalctl -u ollama -f)"
        return 0
    fi
    echo "No log source found. Progress will not be shown."
    LOG_PID=""
    return 1
}

stop_log_tailing() {
    if [ -n "$LOG_PID" ]; then
        kill $LOG_PID 2>/dev/null
        wait $LOG_PID 2>/dev/null
    fi
}

# --- Send tiny request -------------------------------------------------------
send_tiny_request() {
    echo "Sending: 'a dot' (num_predict=10) ..."
    local payload='{"model":"'"$MODEL"'","messages":[{"role":"user","content":"a dot"}],"stream":false,"options":{"num_predict":10}}'
    local response_file=$(mktemp)
    local start_time=$(date +%s)

    # Start log tailing
    start_log_tailing

    # Send request in background with timeout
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

    # Stop log tailing
    stop_log_tailing

    local http_code=$(cat /tmp/ollama_http_code.txt 2>/dev/null || echo "000")
    if [ "$http_code" = "200" ]; then
        echo "SUCCESS: Ollama responded (HTTP 200)."
        echo "Response (first 200 chars):"
        head -c 200 "$response_file"
        echo ""
        rm -f "$response_file" /tmp/ollama_http_code.txt
        return 0
    else
        echo "FAILURE: HTTP $http_code. Response:"
        cat "$response_file"
        rm -f "$response_file" /tmp/ollama_http_code.txt
        return 1
    fi
}

# --- Main --------------------------------------------------------------------
main() {
    if ! pgrep -x "ollama" >/dev/null; then
        echo "Ollama is not running." >&2
        exit 1
    fi
    echo "Ollama is running."
    send_tiny_request
}
main "$@"
