#!/bin/bash
# ============================================================================
# run_progress.sh – launch the CadQuery bridge with progress diagnostics.
# ============================================================================
export LLM_BACKEND="${LLM_BACKEND:-ollama}"
export OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5-coder:7b}"
export OLLAMA_TIMEOUT="${OLLAMA_TIMEOUT:-600}"
export TRANSCRIPT_DB="${TRANSCRIPT_DB:-../transcript_FGc4-TSZYKA.db}"
python3 cad_bridge_progress.py "$@"
