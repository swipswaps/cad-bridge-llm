#!/bin/bash
# ============================================================================
# run.sh – launch the CadQuery bridge with default settings.
# ============================================================================
export LLM_BACKEND="${LLM_BACKEND:-ollama}"
export OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5-coder:7b}"
export TRANSCRIPT_DB="${TRANSCRIPT_DB:-../transcript_FGc4-TSZYKA.db}"
python3 cad_bridge.py "$@"
