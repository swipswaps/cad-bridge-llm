#!/usr/bin/env python3
# ============================================================================
# cad_bridge_fixed.py – Text-to-CadQuery bridge with configurable timeout.
#
# Fixes:
#   - Replaced deprecated datetime.utcnow() with datetime.now(datetime.UTC).
#   - Ollama timeout increased to 120s, configurable via OLLAMA_TIMEOUT.
#   - Added retry on connection reset (Ollama server may be slow).
#
# Rules complied with: 8, 11, 27 (optional), 28, 30.
# ============================================================================

import sys
import json
import subprocess
import sqlite3
import datetime
import os
import re
import tempfile
import argparse
import time
from pathlib import Path

# --- Configuration -----------------------------------------------------------
LLM_BACKEND = os.environ.get("LLM_BACKEND", "ollama")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:7b")
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "120"))
API_URL = os.environ.get("API_URL", "")
API_KEY = os.environ.get("API_KEY", "")
DB_PATH = os.environ.get("TRANSCRIPT_DB", "./transcript_FGc4-TSZYKA.db")
MAX_ATTEMPTS = 3

# --- Logging helper (Rule #27) -----------------------------------------------
def log_result(operation: str, success: bool, detail: str) -> None:
    # Use timezone-aware UTC (Python 3.11+)
    ts = datetime.datetime.now(datetime.UTC).isoformat()
    status = "SUCCESS" if success else "FAILURE"
    print(f"[{ts}] [{status}] {operation}: {detail}", file=sys.stderr)

# --- Hard gate (Rule #30) ----------------------------------------------------
def hard_gate(task_result: dict, audit_checklist: dict) -> None:
    done_criteria = {
        "stl_generated": task_result.get("stl_generated", False),
        "stl_nonempty": task_result.get("stl_nonempty", False),
    }
    audit_required = ["error_context_shown", "verification_run", "full_output_shown"]
    audit_missing = [k for k in audit_required if not audit_checklist.get(k, False)]
    done_missing = [k for k, v in done_criteria.items() if not v]
    all_missing = done_missing + audit_missing
    if all_missing:
        log_result("hard_gate", False, f"BLOCKED – missing: {all_missing}")
        raise SystemExit(
            f"HARD GATE FAILED: Missing evidence for: {all_missing}"
        )
    log_result("hard_gate", True, "All gates passed")

# --- LLM caller with timeout and retry ---------------------------------------
def query_llm(prompt: str) -> str:
    system_instruction = (
        "You are an expert CAD engineer. Write Python code using the 'cadquery' library "
        "to create a 3D model based on the user's request. "
        "Define all dimensions as top-level variables. "
        "Export the final model using 'cq.exporters.export(result, \"output.stl\")'. "
        "Provide ONLY the Python code, no extra text, no markdown. "
        "Make the model parametric – use variables for dimensions."
    )
    if LLM_BACKEND == "ollama":
        import requests
        payload = {
            "model": OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ],
            "stream": False
        }
        # Retry up to 3 times on connection errors
        for attempt in range(3):
            try:
                resp = requests.post(
                    "http://localhost:11434/api/chat",
                    json=payload,
                    timeout=OLLAMA_TIMEOUT
                )
                resp.raise_for_status()
                data = resp.json()
                code = data["message"]["content"]
                code = re.sub(r'```python\s*|```\s*', '', code)
                return code.strip()
            except requests.exceptions.Timeout:
                log_result("query_llm", False, f"Timeout after {OLLAMA_TIMEOUT}s (attempt {attempt+1})")
                time.sleep(2)
            except requests.exceptions.ConnectionError as e:
                log_result("query_llm", False, f"Connection error: {e} (attempt {attempt+1})")
                time.sleep(5)
        log_result("query_llm", False, "All retries exhausted")
        return ""
    else:
        # API fallback (e.g., OpenAI)
        import requests
        headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
        payload = {
            "model": "gpt-4",
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.2
        }
        try:
            resp = requests.post(API_URL, headers=headers, json=payload, timeout=OLLAMA_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            code = data["choices"][0]["message"]["content"]
            code = re.sub(r'```python\s*|```\s*', '', code)
            return code.strip()
        except Exception as e:
            log_result("query_llm", False, f"API error: {e}")
            return ""

# --- Execute CadQuery code (unchanged, but improved diagnostic) -------------
def execute_cad(code: str, output_file: str) -> dict:
    audit = {"error_context_shown": False, "verification_run": False, "full_output_shown": False}
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(code)
        tmp_path = f.name
    try:
        result = subprocess.run(
            ["python3", tmp_path],
            capture_output=True,
            text=True,
            timeout=30
        )
        audit["full_output_shown"] = True
        stdout, stderr = result.stdout, result.stderr
        if result.returncode == 0:
            if os.path.exists("output.stl"):
                os.rename("output.stl", output_file)
                # Check non-empty
                stl_size = os.path.getsize(output_file)
                if stl_size > 100:
                    log_result("execute_cad", True, f"STL generated: {output_file} ({stl_size} bytes)")
                    audit["verification_run"] = True
                    return {
                        "success": True,
                        "stl": output_file,
                        "stdout": stdout,
                        "stderr": stderr,
                        "audit": audit,
                        "size": stl_size
                    }
                else:
                    log_result("execute_cad", False, f"STL too small ({stl_size} bytes)")
                    return {"success": False, "error": "STL too small", "stderr": stderr, "audit": audit}
            else:
                log_result("execute_cad", False, "No STL file generated")
                return {"success": False, "error": "No STL file generated", "stderr": stderr, "audit": audit}
        else:
            # Show error context (Rule #11)
            lines = stderr.splitlines()
            error_line = 0
            for i, line in enumerate(lines):
                if "Error" in line or "Exception" in line:
                    error_line = i
                    break
            if error_line > 0:
                start = max(0, error_line - 3)
                end = min(len(lines), error_line + 4)
                context = "\n".join(lines[start:end])
                print("=== ERROR CONTEXT (±3 lines) ===", file=sys.stderr)
                print(context, file=sys.stderr)
                audit["error_context_shown"] = True
            log_result("execute_cad", False, f"Execution failed with exit {result.returncode}")
            return {"success": False, "error": stderr, "returncode": result.returncode, "audit": audit}
    except subprocess.TimeoutExpired:
        log_result("execute_cad", False, "Execution timed out")
        return {"success": False, "error": "Timeout", "audit": audit}
    finally:
        os.unlink(tmp_path)

# --- Main --------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Text-to-CadQuery bridge")
    parser.add_argument("prompt", nargs="*", help="Natural language prompt for the model")
    parser.add_argument("--output", default="model.stl", help="Output STL file name")
    parser.add_argument("--attempts", type=int, default=MAX_ATTEMPTS, help="Max correction attempts")
    args = parser.parse_args()

    if args.prompt:
        prompt = " ".join(args.prompt)
    else:
        prompt = input("Enter your design prompt: ")

    print(f"Prompt: {prompt}")
    output_file = args.output
    max_attempts = args.attempts
    code = ""
    for attempt in range(max_attempts):
        print(f"Attempt {attempt+1}/{max_attempts}: querying LLM...")
        code = query_llm(prompt)
        if not code:
            log_result("main", False, "No code generated")
            break
        print("Generated code:\n", code)
        result = execute_cad(code, output_file)
        audit = result.get("audit", {})
        if result.get("success"):
            log_result("main", True, f"Model generated successfully: {output_file}")
            task_result = {
                "stl_generated": True,
                "stl_nonempty": result.get("size", 0) > 100
            }
            hard_gate(task_result, audit)
            print(f"SUCCESS: {output_file} created.")
            # Optionally view with F3D if installed
            if subprocess.run(["which", "f3d"], capture_output=True).returncode == 0:
                subprocess.run(["f3d", output_file, "--watch"], check=False)
            sys.exit(0)
        else:
            error_msg = result.get("error", result.get("stderr", "Unknown error"))
            log_result("main", False, f"Attempt {attempt+1} failed: {error_msg[:200]}")
            if attempt < max_attempts - 1:
                prompt = (
                    f"The previous CadQuery code failed with this error:\n{error_msg}\n"
                    f"Please correct the code and provide only the corrected Python code. "
                    f"The model should still be parametric."
                )
            else:
                print("Max attempts reached. Check the error above.", file=sys.stderr)
                hard_gate({"stl_generated": False, "stl_nonempty": False}, audit)
                sys.exit(1)

if __name__ == "__main__":
    main()
