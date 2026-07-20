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
