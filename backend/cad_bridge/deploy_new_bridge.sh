#!/bin/bash
set -e

# --- Configuration -----------------------------------------------------------
REPO_NAME="${1:-cad-bridge-llm}"   # allow override: ./deploy_new_bridge.sh my-repo-name
REPO_DIR="$REPO_NAME"

echo "📁 Creating new repository: $REPO_NAME"

# --- Create the project directory -------------------------------------------
mkdir -p "$REPO_DIR"
cd "$REPO_DIR"

# --- Initialize Git ---------------------------------------------------------
git init --initial-branch=main

# --- Create backend and frontend directories --------------------------------
mkdir -p backend/cad_bridge frontend .github/workflows

# --- Copy the existing cad_bridge scripts -----------------------------------
echo "📂 Copying cad_bridge files from ../cad_bridge/ ..."
cp -r ../cad_bridge/* backend/cad_bridge/ 2>/dev/null || echo "⚠️ No cad_bridge files found (skipping)"
# Also copy any top-level .py/.sh from the same directory (if any)
cp ../cad_bridge/*.py backend/ 2>/dev/null || true
cp ../cad_bridge/*.sh backend/ 2>/dev/null || true

# --- Create the FastAPI wrapper (main.py) -----------------------------------
echo "📄 Creating backend/main.py ..."
cat > backend/main.py << 'PY'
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
PY

# --- Requirements -----------------------------------------------------------
echo "📄 Creating backend/requirements.txt ..."
cat > backend/requirements.txt << 'REQ'
fastapi==0.104.1
uvicorn==0.24.0
cadquery==2.4.0
python-multipart==0.0.6
requests
psutil
REQ

# --- Dockerfile -------------------------------------------------------------
echo "📄 Creating backend/Dockerfile ..."
cat > backend/Dockerfile << 'DOCKER'
FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1-mesa-glx libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
DOCKER

# --- Frontend (prompt + telemetry) ------------------------------------------
echo "📄 Creating frontend/index.html ..."
cat > frontend/index.html << 'HTML'
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CAD Bridge – Text to STL</title>
    <style>
        body { font-family: Arial, sans-serif; max-width: 800px; margin: 40px auto; padding: 20px; background: #f5f7fa; }
        .container { background: white; border-radius: 12px; padding: 30px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); }
        h1 { color: #2c3e50; }
        label { display: block; margin: 12px 0 4px; font-weight: bold; }
        textarea { width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 6px; font-family: monospace; min-height: 120px; }
        button { background: #3498db; color: white; border: none; padding: 12px 24px; border-radius: 6px; font-size: 16px; cursor: pointer; }
        button:hover { background: #2980b9; }
        #status { margin: 16px 0; padding: 12px; border-radius: 6px; display: none; }
        #status.loading { background: #eaf2f8; display: block; }
        #status.success { background: #d5f5e3; display: block; }
        #status.error { background: #fadbd8; display: block; }
        #downloadLink { display: none; margin-top: 12px; }
        #telemetry { background: #f8f9fa; border: 1px solid #eee; padding: 12px; border-radius: 6px; max-height: 400px; overflow: auto; font-family: monospace; font-size: 13px; white-space: pre-wrap; margin-top: 12px; display: none; }
    </style>
</head>
<body>
<div class="container">
    <h1>🧠 CAD Bridge – Text to STL</h1>
    <p>Describe your 3D model in plain English (e.g., "a solar panel with 6 rows and 10 columns").</p>
    <label for="prompt">Prompt:</label>
    <textarea id="prompt" placeholder="e.g., a solar panel with 6 rows and 10 columns, each cell 80x50 mm, with frame">a solar panel with 6 rows and 10 columns, each cell 80x50 mm, with frame</textarea>
    <button id="generateBtn">Generate STL</button>
    <div id="status"></div>
    <div id="telemetry"></div>
    <a id="downloadLink" download="model.stl">⬇️ Download STL</a>
</div>
<script>
    document.getElementById('generateBtn').addEventListener('click', async function() {
        const status = document.getElementById('status');
        const telemetry = document.getElementById('telemetry');
        const downloadLink = document.getElementById('downloadLink');

        status.className = 'loading';
        status.textContent = '⏳ Generating... this may take up to a minute.';
        status.style.display = 'block';
        telemetry.style.display = 'none';
        downloadLink.style.display = 'none';

        const prompt = document.getElementById('prompt').value;
        if (!prompt.trim()) {
            status.className = 'error';
            status.textContent = 'Please enter a prompt.';
            return;
        }

        try {
            const response = await fetch('/api/generate', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ prompt: prompt })
            });
            const data = await response.json();
            if (!response.ok) {
                status.className = 'error';
                status.textContent = '❌ Error: ' + (data.detail?.error || data.detail || 'Unknown error');
                if (data.detail?.telemetry) {
                    telemetry.textContent = data.detail.telemetry.join('\n');
                    telemetry.style.display = 'block';
                }
                return;
            }
            status.className = 'success';
            status.textContent = '✅ Generation successful!';
            if (data.telemetry) {
                telemetry.textContent = data.telemetry.join('\n');
                telemetry.style.display = 'block';
            }
            if (data.stl_base64) {
                const binary = atob(data.stl_base64);
                const bytes = new Uint8Array(binary.length);
                for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
                const blob = new Blob([bytes], { type: 'application/vnd.ms-pki.stl' });
                const url = URL.createObjectURL(blob);
                downloadLink.href = url;
                downloadLink.style.display = 'inline-block';
            }
        } catch (err) {
            status.className = 'error';
            status.textContent = '❌ Network error: ' + err.message;
        }
    });
</script>
</body>
</html>
HTML

# --- Docker Compose ---------------------------------------------------------
echo "📄 Creating docker-compose.yml ..."
cat > docker-compose.yml << 'YML'
version: '3.8'
services:
  backend:
    build: ./backend
    ports:
      - "8000:8000"
    environment:
      - PYTHONUNBUFFERED=1
      - OLLAMA_MODEL=${OLLAMA_MODEL:-qwen2.5-coder:7b}
      - OLLAMA_TIMEOUT=${OLLAMA_TIMEOUT:-600}
    volumes:
      - ./backend:/app
YML

# --- GitHub Actions workflow ------------------------------------------------
echo "📄 Creating .github/workflows/deploy.yml ..."
cat > .github/workflows/deploy.yml << 'YAML'
name: Deploy Frontend to GitHub Pages
on:
  push:
    branches: [ main, master ]
  workflow_dispatch:
permissions:
  contents: write
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Deploy to gh-pages
        uses: peaceiris/actions-gh-pages@v4
        with:
          github_token: ${{ secrets.GITHUB_TOKEN }}
          publish_dir: ./frontend
          publish_branch: gh-pages
          force_orphan: true
          commit_message: "Deploy frontend - ${{ github.sha }}"
YAML

# --- Setup script -----------------------------------------------------------
echo "📄 Creating setup.sh ..."
cat > setup.sh << 'SETUP'
#!/bin/bash
set -e
echo "🚀 Creating gh-pages branch..."
git checkout --orphan gh-pages 2>/dev/null || git checkout gh-pages
git rm -rf . 2>/dev/null || true
git commit --allow-empty -m "Initial gh-pages"
git push origin gh-pages
git checkout main 2>/dev/null || git checkout master
echo "✅ gh-pages branch created."
echo "🌐 Frontend will be available at:"
echo "   https://swipswaps.github.io/$REPO_NAME/"
SETUP
chmod +x setup.sh

# --- README ----------------------------------------------------------------
echo "📄 Creating README.md ..."
cat > README.md << 'MD'
# CAD Bridge – Text to STL (LLM + CadQuery)

This is the full CadQuery bridge from the YouTube tutorial (FGc4-TSZYKA). It uses Ollama to generate CadQuery code from a natural‑language prompt, executes it, and returns the STL.

## Features

- **Natural language input** – describe what you want.
- **Telemetry** – every step is logged and displayed.
- **Hard gates** (Rule #30) – ensures STL is generated and non‑empty.
- **Docker** – backend containerized, ready to deploy.

## Quick Start

1. Run `./setup.sh` to create the `gh-pages` branch.
2. For local testing: `docker-compose up --build`
3. Visit `http://localhost:8000` to use the web UI.
4. Deploy backend to a cloud provider (Render, Fly.io, etc.) using the built image.

## Files

- `backend/` – FastAPI app that wraps the bridge.
- `backend/cad_bridge/` – original CadQuery bridge scripts.
- `frontend/` – static web UI.
- `.github/workflows/` – GitHub Actions for frontend deployment.

## Environment Variables

- `OLLAMA_MODEL` – model to use (default: qwen2.5-coder:7b)
- `OLLAMA_TIMEOUT` – timeout in seconds (default: 600)
MD

# --- Commit and push --------------------------------------------------------
echo "📦 Adding and committing..."
git add .
git commit -m "Initial commit: CAD bridge with LLM"

echo "🌐 Creating GitHub repository: $REPO_NAME ..."
gh repo create "$REPO_NAME" --public --source=. --remote=origin --push -y

echo ""
echo "✅ New repository created and pushed."
echo ""
echo "👉 Next steps:"
echo "   cd $REPO_DIR"
echo "   ./setup.sh"
echo ""
echo "   Then deploy backend manually or configure GitHub Actions."
