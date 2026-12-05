# Development environment

How to set up and work on Margin Notes AI. Everything runs in Docker; the only
requirements on your computer are **Docker (with Docker Compose v2.24+)** and **git**.
Optional: VS Code with the *Dev Containers* extension.

## Files and what they do

| File | Purpose |
|---|---|
| `requirements.in` | The **direct** runtime dependencies (about 12 packages), without versions. Humans edit this file. |
| `requirements.txt` | Generated from `requirements.in`: **every** package (106, incl. dependencies of dependencies) with an exact version and SHA-256 hashes, for Linux / Python 3.12 / CPU-only PyTorch. Installed with `pip install --require-hashes`, so a changed or tampered package is rejected. |
| `requirements-dev.in` / `requirements-dev.txt` | Same idea for development-only tools (pytest, httpx, pip-audit). Constrained to the exact versions of `requirements.txt`. Not installed in production. |
| `scripts/compile_requirements.sh` | Regenerates both `.txt` files with `uv pip compile` (pip-compile compatible; can target Linux from any OS). |
| `Dockerfile.dev` | Development image following the course's reference Dockerfile.dev: pinned Python 3.12 slim base (by digest) with OS security updates; virtual environment in `/opt/venv` (same path as production); pip-audit **build gate**; locked packages incl. dev tools installed with `uv pip sync` (hashes required, wheels only) and checked with `uv pip check`; non-root `appuser` (uid 1000) with its Hugging Face cache in its home; health check; `uvicorn --reload`. Source code is mounted at `/workspace`, not copied. |
| `Dockerfile.prod` | Production image (multi-stage): pip-audit **build gate** (fails on new vulnerabilities), `uv pip sync` with hashes and wheels only, `uv pip check`; runtime stage with OS updates, no pip/uv, non-root user. Pattern adapted from the course's reference Dockerfile. |
| `docker-compose.dev.yml` | Starts the app (hot reload, port 8000) and the llama.cpp server (pinned image digest, model mounted read-only, port 8080). Both ports bound to `127.0.0.1` only. |
| `.devcontainer/devcontainer.json` | Opens the repository inside the dev container in VS Code, with Python extensions; runs the tests after creation. |
| `models.lock` | Exact model versions (Hugging Face commit + SHA-256 of the weights) and the llama.cpp image digest. |
| `.env.example` → `.env` | Settings and secrets (SEC contact e-mail, API key between app and model). `.env` is never committed (`.gitignore`) or copied into images (`.dockerignore`). |
| `reports/pip-audit*.txt`, `reports/trivy-*.txt` | Results of the dependency and container security scans (analysis in `reports/security-findings.md`). |

## First-time setup

```bash
git clone https://github.com/KaterinaTzioumari1/MarginNotesAI.git && cd MarginNotesAI
cp .env.example .env          # then edit: real contact e-mail (+ LLM_API_KEY for production)

# 1. Build the dev image
docker compose -f docker-compose.dev.yml build

# 2. Download the pinned models (LLM ~3 GB + embedding model), SHA-256 verified
docker compose -f docker-compose.dev.yml run --rm --no-deps app python scripts/download_model.py

# 3. Build the knowledge base: download the SEC filings, then index them (~10 min on a CPU)
docker compose -f docker-compose.dev.yml run --rm --no-deps app python -m ingestion.ingest
docker compose -f docker-compose.dev.yml run --rm --no-deps app python -m ingestion.index

# 4. Start everything -> http://localhost:8000
docker compose -f docker-compose.dev.yml up
```

`--no-deps` runs a one-off command in the app container without starting the LLM server.

**VS Code alternative:** after steps 1–3, run *Dev Containers: Reopen in Container*.

## Everyday commands

```bash
# Unit tests
docker compose -f docker-compose.dev.yml run --rm --no-deps app python -m pytest -q

# Evaluation (needs the LLM running: start step 4 first, in another terminal)
docker compose -f docker-compose.dev.yml exec app python -m evaluation.run_eval

# Try the larger comparison model
docker compose -f docker-compose.dev.yml run --rm --no-deps app python scripts/download_model.py --llm comparison
LLM_MODEL_FILE=Qwen3.5-9B-Q4_K_M.gguf LLM_MODEL_KEY=comparison docker compose -f docker-compose.dev.yml up
```

## Security scans

```bash
# Python dependencies (known vulnerabilities, PyPI/OSV advisories)
docker compose -f docker-compose.dev.yml run --rm --no-deps app \
  pip-audit -r requirements.txt --require-hashes --disable-pip > reports/pip-audit.txt

# Our own code: static security analysis (SAST)
docker compose -f docker-compose.dev.yml run --rm --no-deps app \
  bandit -r app ingestion evaluation scripts -f txt -o reports/bandit.txt

# Container image (OS packages + Python packages inside the built image), pinned Trivy version
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.76.2 \
  image marginnotesai-dev-app > reports/trivy-image-dev.txt

# Repository files (dependencies, Dockerfile misconfigurations, leaked secrets)
docker run --rm -v "$PWD":/src aquasec/trivy:0.76.2 \
  fs --scanners vuln,misconfig,secret --skip-dirs /src/data --skip-dirs /src/models /src > reports/trivy-fs.txt
```

## Building the submission ZIPs

```bash
python scripts/make_deliverables.py     # -> dist/Development.zip and dist/Production.zip
```

The script packs the files the assessment asks for, never includes `.env`, keys, models, data or
caches, and scans every packed text file for secrets (stops and reports `file:line` if it finds any).

## Updating a dependency

1. Edit `requirements.in` (or `requirements-dev.in`).
2. `sh scripts/compile_requirements.sh`
3. Rebuild: `docker compose -f docker-compose.dev.yml build`
4. Run the tests and both scans again.
