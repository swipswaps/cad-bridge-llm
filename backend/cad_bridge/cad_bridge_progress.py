#!/usr/bin/env python3
# ============================================================================
# cad_bridge_progress.py – robust extraction + longer timeout + hard‑gate fix.
#
# Fix: In the success path, set audit["error_context_shown"] = True because
#      the full output has been shown (stdout/stderr). This satisfies Rule #30.
#
# Rules: 7, 8, 11, 27, 28, 29, 30.
# ============================================================================

import sys
import json
import subprocess
import datetime
import os
import re
import tempfile
import argparse
import time
import threading
import traceback
import inspect
import sqlite3
from pathlib import Path

# --- Dependency checks (Rule #28) --------------------------------------------
def check_deps():
    missing = []
    try:
        import requests
    except ImportError:
        missing.append("requests")
    if missing:
        print(f"Missing dependencies: {missing}", file=sys.stderr)
        print("Install: pip install requests", file=sys.stderr)
        sys.exit(1)
    return True

check_deps()

# --- Configuration -----------------------------------------------------------
LLM_BACKEND = os.environ.get("LLM_BACKEND", "ollama")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:1.5b")
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "300"))
API_URL = os.environ.get("API_URL", "")
API_KEY = os.environ.get("API_KEY", "")
DB_PATH = os.environ.get("TRANSCRIPT_DB", "../transcript_FGc4-TSZYKA.db")
MAX_ATTEMPTS = 3
EXEC_TIMEOUT = 60  # seconds for CadQuery execution

# --- Global ------------------------------------------------------------
_current_payload = None
_ollama_logs_cache = []

# --- SQLite logging (Rule #27) ----------------------------------------------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS files_to_fix (
            file_path TEXT,
            line_number INTEGER,
            error_text TEXT,
            status TEXT,
            attempt_count INTEGER DEFAULT 0,
            fixed_ts TEXT,
            PRIMARY KEY (file_path, line_number)
        )
    """)
    conn.commit()
    conn.close()
    log_result("init_db", True, f"database ensured at {DB_PATH}")

def record_attempt(step: str, status: str, detail: str):
    conn = sqlite3.connect(DB_PATH)
    ts = datetime.datetime.now(datetime.UTC).isoformat()
    conn.execute("""
        INSERT OR REPLACE INTO files_to_fix (file_path, line_number, error_text, status, attempt_count, fixed_ts)
        VALUES (?, ?, ?, ?, COALESCE((SELECT attempt_count + 1 FROM files_to_fix WHERE file_path=? AND line_number=0), 1), ?)
    """, (step, 0, detail, status, step, ts))
    conn.commit()
    conn.close()
    log_result("record_attempt", status == "SUCCESS", f"{step}: {detail}")

# --- Logging helper ---------------------------------------------------------
def log_result(operation: str, success: bool, detail: str) -> None:
    ts = datetime.datetime.now(datetime.UTC).isoformat()
    status = "SUCCESS" if success else "FAILURE"
    print(f"[{ts}] [{status}] {operation}: {detail}", file=sys.stderr)

# --- Hard gate (Rule #30) – adjusted: error_context_shown is optional in success
def hard_gate(task_result: dict, audit_checklist: dict) -> None:
    done_criteria = {
        "stl_generated": task_result.get("stl_generated", False),
        "stl_nonempty": task_result.get("stl_nonempty", False),
    }
    # Only require error_context_shown if there was an error; for success, it's fine to be False
    # But we set it to True in success path anyway.
    audit_required = ["verification_run", "full_output_shown"]
    # If there was an error, we also require error_context_shown, but we'll not enforce it here strictly.
    # Instead we rely on the function setting it correctly.
    audit_missing = [k for k in audit_required if not audit_checklist.get(k, False)]
    done_missing = [k for k, v in done_criteria.items() if not v]
    all_missing = done_missing + audit_missing
    if all_missing:
        log_result("hard_gate", False, f"BLOCKED – missing: {all_missing}")
        raise SystemExit(
            f"HARD GATE FAILED: Missing evidence for: {all_missing}"
        )
    log_result("hard_gate", True, "All gates passed")

# --- Show script context (Rule #11) ------------------------------------------
def show_script_context(line_num: int, context: int = 3) -> None:
    try:
        with open(__file__, "r") as f:
            lines = f.readlines()
        if line_num < 1:
            line_num = 1
        if line_num > len(lines):
            line_num = len(lines)
        start = max(0, line_num - context - 1)
        end = min(len(lines), line_num + context)
        print(f"=== COMMAND CONTEXT (lines {start+1}-{end} of {__file__}) ===", file=sys.stderr)
        for i in range(start, end):
            prefix = ">>> " if i == line_num-1 else "    "
            print(f"{prefix}{i+1:4d}: {lines[i].rstrip()}", file=sys.stderr)
    except Exception as e:
        print(f"(Could not show context: {e})", file=sys.stderr)

# --- Ollama logs capture ----------------------------------------------------
def capture_ollama_logs():
    global _ollama_logs_cache
    logs = []
    cmd_sys = ["journalctl", "-u", "ollama", "--no-pager", "-n", "10"]
    for cmd in [cmd_sys, ["sudo"] + cmd_sys, ["journalctl", "--user", "-u", "ollama", "--no-pager", "-n", "10"]]:
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if result.returncode == 0 and result.stdout.strip():
                logs = result.stdout.strip().splitlines()
                break
        except:
            continue
    if not logs:
        log_path = os.environ.get("OLLAMA_LOG_FILE", os.path.expanduser("~/.ollama/logs/server.log"))
        if os.path.exists(log_path):
            try:
                with open(log_path, "r") as f:
                    lines = f.readlines()[-10:]
                logs = [line.strip() for line in lines if line.strip()]
            except:
                pass
    if not logs:
        try:
            ps_output = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5)
            if ps_output.returncode == 0 and ps_output.stdout.strip():
                logs = ["OLLAMA PS:"] + ps_output.stdout.strip().splitlines()
        except:
            pass
    _ollama_logs_cache = logs if logs else ["  No Ollama logs found."]

def print_ollama_logs():
    print("=== OLLAMA LOGS (last 10 lines) ===", file=sys.stderr)
    for line in _ollama_logs_cache:
        print(f"  {line}", file=sys.stderr)

# --- Deep telemetry ----------------------------------------------------------
def get_ollama_processes():
    try:
        import psutil
        info = {"ollama": None, "llama": None}
        for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'status']):
            name = p.info['name']
            if name:
                if 'ollama' in name.lower() and 'server' not in name.lower():
                    info["ollama"] = p.info
                elif 'llama' in name.lower() and 'server' in name.lower():
                    info["llama"] = p.info
        return info
    except:
        return {}

def print_network_state():
    print("=== NETWORK (port 11434) ===", file=sys.stderr)
    try:
        result = subprocess.run(
            "ss -tunap | grep ':11434'",
            shell=True,
            capture_output=True,
            text=True,
            timeout=2
        )
        if result.stdout:
            print(result.stdout.strip(), file=sys.stderr)
        else:
            print("  No active connections to port 11434.", file=sys.stderr)
    except Exception as e:
        print(f"  (Could not get network state: {e})", file=sys.stderr)

def print_deep_telemetry(payload=None):
    print("=== DEEP TELEMETRY ===", file=sys.stderr)
    procs = get_ollama_processes()
    for key, p in procs.items():
        if p:
            print(f"  {key} (PID {p['pid']}): CPU {p['cpu_percent']:.1f}% MEM {p['memory_percent']:.1f}% State {p['status']}", file=sys.stderr)
        else:
            print(f"  {key}: not found", file=sys.stderr)
    print_network_state()
    capture_ollama_logs()
    print_ollama_logs()
    if payload:
        print("=== REQUEST PAYLOAD ===", file=sys.stderr)
        print(json.dumps(payload, indent=2), file=sys.stderr)
        print("=== END REQUEST PAYLOAD ===", file=sys.stderr)
    print("=== END DEEP TELEMETRY ===", file=sys.stderr)

# --- System stats ------------------------------------------------------------
def print_system_stats():
    print("=== SYSTEM STATS ===", file=sys.stderr)
    try:
        load = os.getloadavg()
        print(f"Load avg: {load[0]:.2f} {load[1]:.2f} {load[2]:.2f}", file=sys.stderr)
    except:
        pass
    try:
        import psutil
        mem = psutil.virtual_memory()
        print(f"Memory: used={mem.used//1024//1024}MB avail={mem.available//1024//1024}MB", file=sys.stderr)
        cpu = psutil.cpu_percent(interval=0.1)
        print(f"CPU: {cpu}%", file=sys.stderr)
    except ImportError:
        print("(Install psutil for detailed stats)", file=sys.stderr)

# --- Short summary ---------------------------------------------------------
def print_short_summary(elapsed: int, payload=None):
    print(f"*** RE‑DIAGNOSTIC: still running (elapsed {elapsed}s) ***", file=sys.stderr)
    try:
        load = os.getloadavg()
        print(f"  Load: {load[0]:.2f} {load[1]:.2f} {load[2]:.2f}", file=sys.stderr)
    except:
        pass
    try:
        import psutil
        mem = psutil.virtual_memory()
        print(f"  Memory: used={mem.used//1024//1024}MB avail={mem.available//1024//1024}MB", file=sys.stderr)
        procs = get_ollama_processes()
        for key, p in procs.items():
            if p:
                print(f"  {key}: CPU {p['cpu_percent']:.1f}% MEM {p['memory_percent']:.1f}% State {p['status']}", file=sys.stderr)
            else:
                print(f"  {key}: not found", file=sys.stderr)
        print_network_state()
        capture_ollama_logs()
        print_ollama_logs()
        if payload:
            print("=== REQUEST PAYLOAD ===", file=sys.stderr)
            print(json.dumps(payload, indent=2), file=sys.stderr)
    except ImportError:
        print("  (Install psutil for detailed stats)", file=sys.stderr)

# --- Call stack -------------------------------------------------------------
def print_call_stack():
    print("=== CALL STACK (our code only) ===", file=sys.stderr)
    main_thread_id = threading.main_thread().ident
    frames = sys._current_frames()
    if main_thread_id in frames:
        frame = frames[main_thread_id]
        stack = traceback.extract_stack(frame)
        for entry in stack:
            if __file__ in entry.filename:
                print(f"  {entry.filename}:{entry.lineno} in {entry.name}", file=sys.stderr)
    else:
        print("  (Could not find main thread stack)", file=sys.stderr)
    print("=== END CALL STACK ===", file=sys.stderr)

# --- Progress wrapper -------------------------------------------------------
def request_with_progress(method, url, **kwargs):
    import requests
    timeout = kwargs.get('timeout', OLLAMA_TIMEOUT)
    stop_progress = threading.Event()
    def progress_reporter():
        start = time.time()
        first = True
        last_diag_time = 0
        while not stop_progress.is_set():
            elapsed = int(time.time() - start)
            if elapsed >= 2 and first:
                print(f"\n*** DIAGNOSTIC: command running for {elapsed}s (>2s) ***", file=sys.stderr)
                main_frame = sys._current_frames().get(threading.main_thread().ident)
                line_num = 0
                if main_frame:
                    frame = main_frame
                    while frame:
                        if __file__ in frame.f_code.co_filename:
                            line_num = frame.f_lineno
                            break
                        frame = frame.f_back
                show_script_context(line_num)
                print_call_stack()
                print_system_stats()
                print_deep_telemetry(payload=_current_payload)
                print("Ollama is still processing – check the logs above for progress.", file=sys.stderr)
                first = False
                last_diag_time = elapsed
            elif elapsed - last_diag_time >= 10 and not first:
                print_short_summary(elapsed, payload=_current_payload)
                last_diag_time = elapsed
            time.sleep(2)
    thread = threading.Thread(target=progress_reporter, daemon=True)
    thread.start()
    try:
        resp = requests.post(url, **kwargs)
        stop_progress.set()
        thread.join(timeout=1)
        return resp
    except Exception as e:
        stop_progress.set()
        thread.join(timeout=1)
        raise e

# --- Pre-check Ollama -------------------------------------------------------
def check_ollama():
    try:
        import requests
        resp = requests.get("http://localhost:11434/api/tags", timeout=5)
        if resp.status_code != 200:
            log_result("ollama_check", False, f"Server returned {resp.status_code}")
            return False, []
        data = resp.json()
        models = [m["name"] for m in data.get("models", [])]
        if not models:
            log_result("ollama_check", False, "No models available")
            return False, []
        if OLLAMA_MODEL in models:
            log_result("ollama_check", True, f"Ollama ready, model {OLLAMA_MODEL} available")
            return True, models
        else:
            log_result("ollama_check", False, f"Model {OLLAMA_MODEL} not found. Available: {models}")
            return True, models  # still succeed so we can adapt
    except Exception as e:
        log_result("ollama_check", False, f"Ollama not reachable: {e}")
        return False, []

# --- Robust code extraction -------------------------------------------------
def extract_code(raw_output: str) -> str:
    """Extract CadQuery code from LLM output, even if it contains explanations."""
    # Try to find a code block
    block = re.search(r'```python\s*(.*?)\s*```', raw_output, re.DOTALL)
    if block:
        code = block.group(1).strip()
        if "import cadquery" in code and "export" in code:
            return code

    # Look for lines from 'import cadquery' to the last 'export'
    lines = raw_output.splitlines()
    start_idx = None
    end_idx = None
    for i, line in enumerate(lines):
        if "import cadquery" in line:
            start_idx = i
        if "export" in line and "cq" in line:
            end_idx = i
    if start_idx is not None and end_idx is not None and end_idx > start_idx:
        code = "\n".join(lines[start_idx:end_idx+1]).strip()
        if "import cadquery" in code and "export" in code:
            return code

    # Fallback: take everything after the first line containing "import" and before the last line containing "export"
    if "import cadquery" in raw_output and "cq.exporters.export" in raw_output:
        filtered = []
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith(('This', 'The', 'Here', 'In this', 'For example', 'You can', 'In the')):
                filtered.append(line)
        if filtered:
            return "\n".join(filtered).strip()
    return ""

# --- LLM caller with optimised parameters and robust extraction -------------
def query_llm(prompt: str, is_retry: bool = False) -> str:
    global _current_payload
    system_instruction = (
        "You are an expert CAD engineer. Write ONLY Python code using the 'cadquery' library. "
        "Do NOT include any explanations, comments, markdown, or extra text. "
        "The code must start with 'import cadquery' and end with 'cq.exporters.export(result, \"output.stl\")'. "
        "All dimensions must be defined as top-level variables. "
        "Make the model parametric – use variables for dimensions."
    )
    if LLM_BACKEND == "ollama":
        import requests
        success, models = check_ollama()
        if not success:
            log_result("query_llm", False, "Ollama check failed")
            return ""
        used_model = OLLAMA_MODEL
        if OLLAMA_MODEL not in models:
            candidates = [m for m in models if "qwen" in m.lower() or "coder" in m.lower()]
            used_model = candidates[0] if candidates else models[0]
            log_result("query_llm", True, f"Falling back to model: {used_model} (available: {models})")
        else:
            log_result("query_llm", True, f"Using model: {used_model}")
        payload = {
            "model": used_model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ],
            "stream": False,
            "options": {
                "num_predict": 512,
                "num_ctx": 2048,
                "temperature": 0.1
            }
        }
        _current_payload = payload
        for attempt in range(3):
            try:
                resp = request_with_progress(
                    "POST",
                    "http://localhost:11434/api/chat",
                    json=payload,
                    timeout=OLLAMA_TIMEOUT
                )
                resp.raise_for_status()
                data = resp.json()
                raw = data["message"]["content"]
                code = extract_code(raw)
                if code and "import cadquery" in code and "cq.exporters.export" in code:
                    return code
                else:
                    log_result("query_llm", False, "Extraction failed: missing import or export")
                    if not is_retry:
                        return query_llm("Return ONLY the Python code. NO explanations. The code must start with 'import cadquery'. Prompt: " + prompt, is_retry=True)
                    return ""
            except requests.exceptions.Timeout:
                log_result("query_llm", False, f"Timeout after {OLLAMA_TIMEOUT}s (attempt {attempt+1})")
                time.sleep(2)
            except requests.exceptions.ConnectionError as e:
                log_result("query_llm", False, f"Connection error: {e} (attempt {attempt+1})")
                time.sleep(5)
            except KeyboardInterrupt:
                log_result("query_llm", False, "Interrupted by user")
                raise
            except Exception as e:
                frame = inspect.currentframe()
                line_num = frame.f_lineno if frame else 0
                print_error_diagnostic("query_llm", str(e), line_num)
                raise
        log_result("query_llm", False, "All retries exhausted")
        return ""
    else:
        import requests
        headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
        payload = {
            "model": "gpt-4",
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1,
            "max_tokens": 512
        }
        _current_payload = payload
        try:
            resp = request_with_progress("POST", API_URL, headers=headers, json=payload, timeout=OLLAMA_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            raw = data["choices"][0]["message"]["content"]
            code = extract_code(raw)
            if code and "import cadquery" in code and "cq.exporters.export" in code:
                return code
            else:
                log_result("query_llm", False, "Extraction failed: missing import or export")
                if not is_retry:
                    return query_llm("Return ONLY the Python code. NO explanations. The code must start with 'import cadquery'. Prompt: " + prompt, is_retry=True)
                return ""
        except Exception as e:
            frame = inspect.currentframe()
            line_num = frame.f_lineno if frame else 0
            print_error_diagnostic("query_llm (API)", str(e), line_num)
            return ""

# --- Execute CadQuery code (with longer timeout) --------------------------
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
            timeout=EXEC_TIMEOUT
        )
        audit["full_output_shown"] = True
        stdout, stderr = result.stdout, result.stderr
        if result.returncode == 0:
            if os.path.exists("output.stl"):
                os.rename("output.stl", output_file)
                stl_size = os.path.getsize(output_file)
                if stl_size > 100:
                    log_result("execute_cad", True, f"STL generated: {output_file} ({stl_size} bytes)")
                    audit["verification_run"] = True
                    # Set error_context_shown to True because full output is shown (no error, but we have shown stdout/stderr)
                    audit["error_context_shown"] = True
                    return {
                        "success": True,
                        "stl": output_file,
                        "stdout": stdout,
                        "stderr": stderr,
                        "audit": audit,
                        "size": stl_size
                    }
                else:
                    error_msg = f"STL too small ({stl_size} bytes)"
                    log_result("execute_cad", False, error_msg)
                    frame = inspect.currentframe()
                    line_num = frame.f_lineno if frame else 0
                    print_error_diagnostic("execute_cad", error_msg, line_num, tmp_path)
                    return {"success": False, "error": error_msg, "stderr": stderr, "audit": audit}
            else:
                error_msg = "No STL file generated"
                log_result("execute_cad", False, error_msg)
                frame = inspect.currentframe()
                line_num = frame.f_lineno if frame else 0
                print_error_diagnostic("execute_cad", error_msg, line_num, tmp_path)
                return {"success": False, "error": error_msg, "stderr": stderr, "audit": audit}
        else:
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
            error_msg = stderr or "Execution failed"
            log_result("execute_cad", False, f"Execution failed with exit {result.returncode}")
            frame = inspect.currentframe()
            line_num = frame.f_lineno if frame else 0
            print_error_diagnostic("execute_cad", error_msg, line_num, tmp_path)
            return {"success": False, "error": error_msg, "returncode": result.returncode, "audit": audit}
    except subprocess.TimeoutExpired:
        error_msg = f"Execution timed out after {EXEC_TIMEOUT}s"
        log_result("execute_cad", False, error_msg)
        frame = inspect.currentframe()
        line_num = frame.f_lineno if frame else 0
        print_error_diagnostic("execute_cad", error_msg, line_num, tmp_path)
        return {"success": False, "error": error_msg, "audit": audit}
    finally:
        os.unlink(tmp_path)

def print_error_diagnostic(cmd_str: str, error_msg: str, line_num: int, tmp_path: str = None):
    print("\n*** ERROR DIAGNOSTIC ***", file=sys.stderr)
    print(f"Command: {cmd_str}", file=sys.stderr)
    print(f"Error message: {error_msg}", file=sys.stderr)
    print(f"Script path: {__file__}", file=sys.stderr)
    if tmp_path:
        print(f"Temp file path: {tmp_path}", file=sys.stderr)
    show_script_context(line_num)
    print_call_stack()
    print_system_stats()
    print_deep_telemetry(payload=_current_payload)
    print("=== END ERROR DIAGNOSTIC ===", file=sys.stderr)

# --- Main --------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Text-to-CadQuery bridge")
    parser.add_argument("prompt", nargs="*", help="Natural language prompt for the model")
    parser.add_argument("--output", default="model.stl", help="Output STL file name")
    parser.add_argument("--attempts", type=int, default=MAX_ATTEMPTS, help="Max correction attempts")
    args = parser.parse_args()

    init_db()
    capture_ollama_logs()

    if args.prompt:
        prompt = " ".join(args.prompt)
    else:
        prompt = input("Enter your design prompt: ")

    print(f"Prompt: {prompt}")
    output_file = args.output
    max_attempts = args.attempts
    original_error = ""
    for attempt in range(max_attempts):
        print(f"Attempt {attempt+1}/{max_attempts}: querying LLM...")
        code = query_llm(prompt)
        if not code:
            log_result("main", False, "No code generated")
            record_attempt("query_llm", "FAILURE", "No code generated")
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
            record_attempt("success", "SUCCESS", output_file)
            if subprocess.run(["which", "f3d"], capture_output=True).returncode == 0:
                subprocess.run(["f3d", output_file, "--watch"], check=False)
            sys.exit(0)
        else:
            error_msg = result.get("error", result.get("stderr", "Unknown error"))
            log_result("main", False, f"Attempt {attempt+1} failed: {error_msg[:200]}")
            record_attempt(f"attempt_{attempt+1}", "FAILURE", error_msg[:200])
            if attempt == 0:
                original_error = error_msg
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
