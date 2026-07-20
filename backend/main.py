import subprocess
import tempfile
import os
import base64
import datetime
import sys
import shutil
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List
import traceback

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class PromptRequest(BaseModel):
    prompt: str
    output: str = "model.stl"

class GenerateResponse(BaseModel):
    stl_base64: str
    telemetry: List[str]
    success: bool

def log(telemetry: List[str], msg: str, success=True):
    ts = datetime.datetime.utcnow().isoformat()
    status = "OK" if success else "FAIL"
    line = f"[{ts}] [{status}] {msg}"
    telemetry.append(line)
    print(line, file=sys.stderr)

@app.post("/api/generate")
async def generate_prompt(req: PromptRequest):
    telemetry = []
    try:
        log(telemetry, f"Received prompt: {req.prompt[:100]}...")
        with tempfile.TemporaryDirectory() as tmpdir:
            bridge_src = os.path.join(os.path.dirname(__file__), "cad_bridge")
            if not os.path.isdir(bridge_src):
                raise FileNotFoundError("cad_bridge directory not found in backend")
            shutil.copytree(bridge_src, tmpdir, dirs_exist_ok=True)

            cmd = [
                "python3",
                os.path.join(tmpdir, "cad_bridge_progress.py"),
                req.prompt,
                "--output",
                req.output
            ]
            env = os.environ.copy()
            env["OLLAMA_MODEL"] = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
            env["OLLAMA_TIMEOUT"] = os.getenv("OLLAMA_TIMEOUT", "600")

            log(telemetry, f"Running bridge with model {env['OLLAMA_MODEL']}...")
            result = subprocess.run(
                cmd,
                cwd=tmpdir,
                capture_output=True,
                text=True,
                timeout=int(env["OLLAMA_TIMEOUT"]) + 30
            )
            if result.stdout:
                for line in result.stdout.splitlines():
                    log(telemetry, f"BRIDGE: {line}")
            if result.stderr:
                for line in result.stderr.splitlines():
                    log(telemetry, f"BRIDGE_ERR: {line}", success=False)

            if result.returncode != 0:
                log(telemetry, f"Bridge failed with exit {result.returncode}", success=False)
                raise Exception(f"Bridge failed: {result.stderr[:500]}")

            stl_path = os.path.join(tmpdir, req.output)
            if not os.path.exists(stl_path):
                log(telemetry, "No STL file generated", success=False)
                raise Exception("No STL file generated")

            with open(stl_path, "rb") as f:
                stl_data = f.read()
            stl_base64 = base64.b64encode(stl_data).decode("ascii")
            log(telemetry, f"STL generated: {len(stl_data)} bytes")

            return GenerateResponse(stl_base64=stl_base64, telemetry=telemetry, success=True)

    except subprocess.TimeoutExpired:
        log(telemetry, "Bridge timed out", success=False)
        raise HTTPException(status_code=504, detail="Generation timed out")
    except Exception as e:
        log(telemetry, f"Error: {str(e)}", success=False)
        log(telemetry, traceback.format_exc(), success=False)
        raise HTTPException(status_code=500, detail={"error": str(e), "telemetry": telemetry})
